#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d12.h>
#include <wrl/client.h>
#include <MinHook.h>
#include <atomic>
#include <mutex>
#include <unordered_map>
#include <vector>
#include <memory>
#include <cstdio>
#include <cstdint>
#include <algorithm>
#pragma comment(lib, "user32.lib")
using Microsoft::WRL::ComPtr;
using RTV = void (STDMETHODCALLTYPE*)(ID3D12Device*,ID3D12Resource*,const D3D12_RENDER_TARGET_VIEW_DESC*,D3D12_CPU_DESCRIPTOR_HANDLE);
using Barrier = void (STDMETHODCALLTYPE*)(ID3D12GraphicsCommandList7*,UINT32,const D3D12_BARRIER_GROUP*);
using Execute = void (STDMETHODCALLTYPE*)(ID3D12CommandQueue*,UINT,ID3D12CommandList* const*);
using Reset = HRESULT (STDMETHODCALLTYPE*)(ID3D12GraphicsCommandList*,ID3D12CommandAllocator*,ID3D12PipelineState*);
static RTV origRTV; static Barrier origBarrier; static Execute origExecute; static Reset origReset;
static std::mutex mu;
static std::atomic<bool> ready{false};
static std::atomic<bool> enabled{false};
static std::atomic<unsigned> outstanding{0};
static std::atomic<unsigned long long> copies{0}, submissions{0};
static std::unordered_map<ID3D12Resource*,ComPtr<ID3D12Resource>> candidates;
struct Upload { ComPtr<ID3D12Resource> buffer, target; Upload(){++outstanding;} ~Upload(){--outstanding;} };
using Ref=std::shared_ptr<Upload>;
struct Recording { std::vector<Ref> refs; bool submitted=false; };
static std::unordered_map<ID3D12CommandList*,Recording> recordings;
struct Pending { ComPtr<ID3D12Fence> fence; std::vector<Ref> refs; };
static std::vector<Pending> pending;
static std::vector<Ref> quarantine;
static HANDLE mapping=nullptr; static const unsigned char* pixels=nullptr;
static void log(const char* s){OutputDebugStringA(s);}
static bool candidate(ID3D12Resource* r){
 if(!r)return false; auto d=r->GetDesc();
 return d.Dimension==D3D12_RESOURCE_DIMENSION_TEXTURE2D && d.Width==512 && d.Height==1024 && d.DepthOrArraySize==1 && d.MipLevels==1 && d.SampleDesc.Count==1 && (d.Format==DXGI_FORMAT_R8G8B8A8_UNORM || d.Format==DXGI_FORMAT_R8G8B8A8_UNORM_SRGB || d.Format==DXGI_FORMAT_R8G8B8A8_TYPELESS) && (d.Flags&D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET);
}
static void STDMETHODCALLTYPE hookRTV(ID3D12Device* d,ID3D12Resource* r,const D3D12_RENDER_TARGET_VIEW_DESC* v,D3D12_CPU_DESCRIPTOR_HANDLE h){
 origRTV(d,r,v,h); if(!ready || !candidate(r))return;
 std::lock_guard<std::mutex> l(mu); if(candidates.size()<16 && !candidates.count(r)){candidates[r]=r; log("[PocketDroid] v4.3 candidate registered\n");}
}
static void collect(){pending.erase(std::remove_if(pending.begin(),pending.end(),[](const Pending& p){auto n=p.fence->GetCompletedValue();return n!=UINT64_MAX && n>=1;}),pending.end());}
static bool connect(){if(pixels)return true; mapping=OpenFileMappingW(FILE_MAP_READ,FALSE,L"Local\\GTA6_VPhone_FB"); if(!mapping)return false; pixels=(const unsigned char*)MapViewOfFile(mapping,FILE_MAP_READ,0,0,64+512*1024*4); if(!pixels){CloseHandle(mapping);mapping=nullptr;return false;}return true;}
struct CachedFrame { Ref ref; uint32_t seq=0; };
static std::unordered_map<ID3D12Resource*,CachedFrame> lastFrames;
static std::atomic<unsigned long long> reused{0}, missed{0};
static Ref freshUpload(ID3D12Resource* target, uint32_t& acceptedSeq){
 if(outstanding>=64 || !connect())return {};
 auto hdr=reinterpret_cast<const volatile uint32_t*>(pixels);
 if(hdr[0]!=0x56504846 || hdr[1]!=512 || hdr[2]!=1024 || !hdr[3])return {};
 ComPtr<ID3D12Device> dev; if(FAILED(target->GetDevice(IID_PPV_ARGS(&dev))))return {};
 auto u=std::make_shared<Upload>(); u->target=target;
 D3D12_HEAP_PROPERTIES heap{};heap.Type=D3D12_HEAP_TYPE_UPLOAD;heap.CreationNodeMask=heap.VisibleNodeMask=1;
 D3D12_RESOURCE_DESC d{};d.Dimension=D3D12_RESOURCE_DIMENSION_BUFFER;d.Width=512ull*1024*4;d.Height=1;d.DepthOrArraySize=1;d.MipLevels=1;d.SampleDesc.Count=1;d.Layout=D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
 if(FAILED(dev->CreateCommittedResource(&heap,D3D12_HEAP_FLAG_NONE,&d,D3D12_RESOURCE_STATE_GENERIC_READ,nullptr,IID_PPV_ARGS(&u->buffer))))return {};
 unsigned char* dst=nullptr;D3D12_RANGE noRead{0,0};if(FAILED(u->buffer->Map(0,&noRead,reinterpret_cast<void**>(&dst))))return {};
 auto seq=hdr[3];auto src=pixels+64;
 for(size_t i=0;i<512ull*1024*4;i+=4){dst[i]=src[i+2];dst[i+1]=src[i+1];dst[i+2]=src[i];dst[i+3]=255;}
 D3D12_RANGE written{0,512ull*1024*4};u->buffer->Unmap(0,&written);
 if(seq!=hdr[3])return {}; // best effort; producer does not implement a seqlock
 acceptedSeq=seq;
 return u;
}
static Ref upload(ID3D12Resource* target){
 auto& cache=lastFrames[target];
 if(connect()){
  auto hdr=reinterpret_cast<const volatile uint32_t*>(pixels);
  if(cache.ref && hdr[3]==cache.seq){++reused;return cache.ref;}
  uint32_t seq=0;
  auto next=freshUpload(target,seq);
  if(next){cache.ref=next;cache.seq=seq;return next;}
 }
 if(cache.ref){++reused;return cache.ref;}
 ++missed;return {};
}
static bool whole(const D3D12_BARRIER_SUBRESOURCE_RANGE& s){return s.IndexOrFirstMipLevel==0xFFFFFFFFu || (s.IndexOrFirstMipLevel==0 && (s.NumMipLevels==0 || (s.NumMipLevels==1 && s.FirstArraySlice==0 && s.NumArraySlices==1 && s.FirstPlane==0 && s.NumPlanes==1)));}
static void STDMETHODCALLTYPE hookBarrier(ID3D12GraphicsCommandList7* list,UINT32 count,const D3D12_BARRIER_GROUP* groups){
 if(ready && groups && list->GetType()==D3D12_COMMAND_LIST_TYPE_DIRECT && enabled.load()){
  std::lock_guard<std::mutex> l(mu);collect();
  // Only inject before an explicit whole-texture RT -> shader-resource transition.
  for(UINT32 i=0;i<count;++i){auto& g=groups[i];if(g.Type!=D3D12_BARRIER_TYPE_TEXTURE || !g.pTextureBarriers)continue;
   for(UINT32 j=0;j<g.NumBarriers;++j){auto& b=g.pTextureBarriers[j];
    if(!candidates.count(b.pResource) || b.LayoutBefore!=D3D12_BARRIER_LAYOUT_RENDER_TARGET || !(b.AccessBefore&D3D12_BARRIER_ACCESS_RENDER_TARGET) || !(b.AccessAfter&D3D12_BARRIER_ACCESS_SHADER_RESOURCE) || b.Flags!=D3D12_TEXTURE_BARRIER_FLAG_NONE || !whole(b.Subresources))continue;
    auto u=upload(b.pResource);if(!u)continue;
    auto& rec=recordings[static_cast<ID3D12CommandList*>(list)];rec.refs.push_back(u);
    D3D12_TEXTURE_BARRIER t=b;t.SyncBefore=D3D12_BARRIER_SYNC_RENDER_TARGET;t.SyncAfter=D3D12_BARRIER_SYNC_COPY;t.AccessBefore=D3D12_BARRIER_ACCESS_RENDER_TARGET;t.AccessAfter=D3D12_BARRIER_ACCESS_COPY_DEST;t.LayoutAfter=D3D12_BARRIER_LAYOUT_COPY_DEST;
    D3D12_BARRIER_GROUP one{};one.Type=D3D12_BARRIER_TYPE_TEXTURE;one.NumBarriers=1;one.pTextureBarriers=&t;origBarrier(list,1,&one);
    D3D12_TEXTURE_COPY_LOCATION from{},to{};from.pResource=u->buffer.Get();from.Type=D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;from.PlacedFootprint.Footprint={DXGI_FORMAT_R8G8B8A8_UNORM,512,1024,1,2048};to.pResource=b.pResource;to.Type=D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;to.SubresourceIndex=0;
    list->CopyTextureRegion(&to,0,0,0,&from,nullptr);
    t.SyncBefore=D3D12_BARRIER_SYNC_COPY;t.SyncAfter=D3D12_BARRIER_SYNC_RENDER_TARGET;t.AccessBefore=D3D12_BARRIER_ACCESS_COPY_DEST;t.AccessAfter=D3D12_BARRIER_ACCESS_RENDER_TARGET;t.LayoutBefore=D3D12_BARRIER_LAYOUT_COPY_DEST;t.LayoutAfter=D3D12_BARRIER_LAYOUT_RENDER_TARGET;origBarrier(list,1,&one);
    auto n=++copies;if(n==1 || n%120==0)log("[PocketDroid] v4.3 Android copy recorded\n");
   }
  }
 }
 origBarrier(list,count,groups);
}
static void STDMETHODCALLTYPE hookExecute(ID3D12CommandQueue* q,UINT n,ID3D12CommandList* const* lists){
 if(!ready){origExecute(q,n,lists);return;}
 std::lock_guard<std::mutex> l(mu);collect();std::vector<Ref> refs;
 for(UINT i=0;i<n;++i){auto it=recordings.find(lists[i]);if(it!=recordings.end()){refs.insert(refs.end(),it->second.refs.begin(),it->second.refs.end());it->second.submitted=true;}}
 origExecute(q,n,lists);if(refs.empty())return;
 ComPtr<ID3D12Device> dev;ComPtr<ID3D12Fence> fence;
 if(SUCCEEDED(q->GetDevice(IID_PPV_ARGS(&dev))) && SUCCEEDED(dev->CreateFence(0,D3D12_FENCE_FLAG_NONE,IID_PPV_ARGS(&fence))) && SUCCEEDED(q->Signal(fence.Get(),1))){pending.push_back({fence,std::move(refs)});auto k=++submissions;if(k==1 || k%120==0)log("[PocketDroid] v4.3 copy submitted and fenced\n");}
 else {quarantine.insert(quarantine.end(),refs.begin(),refs.end());log("[PocketDroid] v4.3 fence failed; retaining upload\n");}
}
static HRESULT STDMETHODCALLTYPE hookReset(ID3D12GraphicsCommandList* list,ID3D12CommandAllocator* a,ID3D12PipelineState* p){
 auto hr=origReset(list,a,p);if(SUCCEEDED(hr) && ready){std::lock_guard<std::mutex> l(mu);auto it=recordings.find(static_cast<ID3D12CommandList*>(list));if(it!=recordings.end()){recordings.erase(it);}collect();}return hr;
}
static void** table(void* p){return *reinterpret_cast<void***>(p);}
static bool hook(void* target,void* detour,void** original){return MH_CreateHook(target,detour,original)==MH_OK && MH_EnableHook(target)==MH_OK;}
static DWORD WINAPI init(void*){
 log("[PocketDroid] v4.3 experimental Android injection\n");
 ComPtr<ID3D12Device> d;ComPtr<ID3D12CommandAllocator> a;ComPtr<ID3D12GraphicsCommandList> l;ComPtr<ID3D12GraphicsCommandList7> l7;ComPtr<ID3D12CommandQueue> q;
 D3D12_COMMAND_QUEUE_DESC qd{};qd.Type=D3D12_COMMAND_LIST_TYPE_DIRECT;
 if(FAILED(D3D12CreateDevice(nullptr,D3D_FEATURE_LEVEL_12_0,IID_PPV_ARGS(&d))) || FAILED(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT,IID_PPV_ARGS(&a))) || FAILED(d->CreateCommandList(0,D3D12_COMMAND_LIST_TYPE_DIRECT,a.Get(),nullptr,IID_PPV_ARGS(&l))) || FAILED(l.As(&l7)) || FAILED(d->CreateCommandQueue(&qd,IID_PPV_ARGS(&q)))){log("[PocketDroid] v4.3 D3D12 initialization failed\n");return 1;}
 if(MH_Initialize()!=MH_OK)return 1;
 if(!hook(table(d.Get())[20],(void*)hookRTV,(void**)&origRTV) || !hook(table(q.Get())[10],(void*)hookExecute,(void**)&origExecute) || !hook(table(l.Get())[10],(void*)hookReset,(void**)&origReset) || !hook(table(l7.Get())[80],(void*)hookBarrier,(void**)&origBarrier)){log("[PocketDroid] v4.3 hook failed; injection disabled\n");return 1;}
 l->Close();ready=true;log("[PocketDroid] v4.3 hooks active\n");
 bool wasDown=(GetAsyncKeyState('7')&0x8000)!=0;
 log("[PocketDroid] Injection OFF by default; press 7 to toggle\n");
 ULONGLONG lastStats=GetTickCount64();
 while(true){
  Sleep(10);
  bool down=(GetAsyncKeyState('7')&0x8000)!=0;
  if(down && !wasDown){bool next=!enabled.load();enabled.store(next);log(next?"[PocketDroid] Injection ON\n":"[PocketDroid] Injection OFF\n");}
  wasDown=down;
  auto now=GetTickCount64();if(now-lastStats<5000)continue;lastStats=now;
  char s[256];sprintf_s(s,"[PocketDroid] v4.3 copies=%llu submissions=%llu retained=%u reused=%llu missed=%llu\n",copies.load(),submissions.load(),outstanding.load(),reused.load(),missed.load());log(s);}return 0;
}
BOOL APIENTRY DllMain(HMODULE m,DWORD reason,LPVOID){if(reason==DLL_PROCESS_ATTACH){DisableThreadLibraryCalls(m);auto t=CreateThread(nullptr,0,init,nullptr,0,nullptr);if(t)CloseHandle(t);}return TRUE;}
