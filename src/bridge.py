"""Headless scrcpy raw H264 -> PocketDroid shared framebuffer."""
import argparse, pathlib, subprocess, socket, time, mmap, struct, secrets
import ctypes, threading
import av
import numpy as np
import cv2

W,H=512,1024
MAGIC=0x56504846
SIZE=64+2048*2048*4

def touch_worker(sock, state, stop):
    import win32gui, win32con
    from ctypes import wintypes as wt
    u=ctypes.windll.user32
    class RID(ctypes.Structure):
        _fields_=[('page',wt.USHORT),('usage',wt.USHORT),('flags',wt.DWORD),('hwnd',wt.HWND)]
    class Header(ctypes.Structure):
        _fields_=[('type',wt.DWORD),('size',wt.DWORD),('device',wt.HANDLE),('param',wt.WPARAM)]
    class Mouse(ctypes.Structure):
        _fields_=[('flags',wt.USHORT),('buttons',wt.ULONG),('raw',wt.ULONG),('dx',wt.LONG),('dy',wt.LONG),('extra',wt.ULONG)]
    u.GetRawInputData.argtypes=[wt.HANDLE,wt.UINT,ctypes.c_void_p,ctypes.POINTER(wt.UINT),wt.UINT]
    u.GetRawInputData.restype=wt.UINT
    u.RegisterRawInputDevices.argtypes=[ctypes.POINTER(RID),wt.UINT,wt.UINT]
    x=y=.5; mode=False; enabled=False; down=False; last=None
    old={k:False for k in (0x37,0x38,0x39,0x04,2)}
    def send(action,pos):
        px,py,w,h=pos
        sock.sendall(struct.pack('>BBQiiHHHII',2,action,0xfffffffffffffffe,px,py,w,h,0 if action==1 else 65535,0,0))
    def android_key(code):
        for action in (0,1): sock.sendall(struct.pack('>BBIII',0,action,code,0,0))
    def wnd(hwnd,msg,wp,lp):
        nonlocal x,y
        if msg==0x00FF:
            n=wt.UINT(0); hs=ctypes.sizeof(Header)
            u.GetRawInputData(lp,0x10000003,None,ctypes.byref(n),hs)
            if n.value>=hs+ctypes.sizeof(Mouse):
                buf=ctypes.create_string_buffer(n.value)
                if u.GetRawInputData(lp,0x10000003,buf,ctypes.byref(n),hs)==n.value:
                    hdr=Header.from_buffer_copy(buf)
                    if hdr.type==0 and mode and enabled:
                        m=Mouse.from_buffer_copy(buf,hs)
                        if not m.flags&1:
                            x=max(0.,min(1.,x+m.dx/650.)); y=max(0.,min(1.,y+m.dy/1200.))
            return 0
        return win32gui.DefWindowProc(hwnd,msg,wp,lp)
    hwnd=None
    try:
        wc=win32gui.WNDCLASS(); wc.lpszClassName='PocketDroidRawInput'; wc.lpfnWndProc=wnd
        atom=win32gui.RegisterClass(wc)
        hwnd=win32gui.CreateWindow(atom,'PocketDroid input',0,0,0,0,0,0,0,0,None)
        rid=RID(1,2,0x100,hwnd)
        if not u.RegisterRawInputDevices(ctypes.byref(rid),1,ctypes.sizeof(rid)): raise ctypes.WinError()
        print('Raw mouse ready. 7 display, 8 control mode, 9 Home.',flush=True)
        while not stop.wait(.004):
            win32gui.PumpWaitingMessages()
            keys={k:bool(u.GetAsyncKeyState(k)&0x8000) for k in old}
            edge=lambda k:keys[k] and not old[k]
            if edge(0x37):
                enabled=not enabled; mode=False
                print("Display tracking:", "ON" if enabled else "OFF", flush=True)
            if edge(0x38):
                enabled=True
                mode=not mode; print('Touch mode:', 'ON' if mode else 'OFF',flush=True)
            state['cursor']=(x,y) if mode and enabled else None
            dims=state.get('dims')
            if mode and enabled and dims:
                w,h=dims; pos=(round(x*(w-1)),round(y*(h-1)),w,h)
                if edge(0x39): android_key(3); print("Android Home", flush=True)
                if edge(2): android_key(4)
                if edge(0x04) and not down: send(0,pos); down=True; last=pos
                elif down and keys[0x04] and pos!=last: send(2,pos); last=pos
                elif down and not keys[0x04]: send(1,last); down=False
            elif down: send(1,last); down=False
            old=keys
    except Exception as e:
        print('Touch worker stopped:',repr(e),flush=True)
    finally:
        state['cursor']=None
        if down:
            try: send(1,last)
            except OSError: pass
        if hwnd: win32gui.DestroyWindow(hwnd)

def publisher(fb,state,stop):
    seq=struct.unpack_from('<I',fb,12)[0]
    previous=None
    while not stop.wait(.008):
        frame=state.get('frame'); cursor=state.get('cursor')
        if frame is None: continue
        if previous is not None and previous[0] is frame and previous[1]==cursor: continue
        canvas,rect=frame
        if cursor is not None:
            canvas=canvas.copy(); x,y,w,h=rect
            pt=(x+round(cursor[0]*(w-1)),y+round(cursor[1]*(h-1)))
            cv2.circle(canvas,pt,8,(0,0,0,255),3,cv2.LINE_AA)
            cv2.circle(canvas,pt,8,(255,255,255,255),1,cv2.LINE_AA)
        fb[64:64+W*H*4]=canvas.tobytes()
        seq=(seq+1)&0xffffffff; struct.pack_into('<I',fb,12,seq)
        previous=(frame,cursor)

def audio_worker(sock, stop):
    # Raw scrcpy PCM: signed 16-bit little-endian, stereo, 48 kHz.
    try:
        import sounddevice as sd
        pending = b''
        with sd.RawOutputStream(samplerate=48000, channels=2, dtype='int16',
                                latency='low', blocksize=480) as out:
            print('Android audio output ready.', flush=True)
            while not stop.is_set():
                data = sock.recv(3840)
                if not data: break
                pending += data
                n = len(pending) // 4 * 4
                if n:
                    out.write(pending[:n])
                    pending = pending[n:]
    except Exception as e:
        if not stop.is_set(): print('Audio stopped:', repr(e), flush=True)
        # Keep draining so audio failure cannot block the server.
        try:
            while not stop.is_set() and sock.recv(16384): pass
        except OSError: pass

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--scrcpy-dir',type=pathlib.Path,required=True)
    p.add_argument('--serial',required=True)
    p.add_argument('--version',default='5.0.1')
    p.add_argument('--fps',type=int,choices=(30,60),default=60)
    p.add_argument('--bitrate',type=int,default=8)
    p.add_argument('--stop-file',type=pathlib.Path)
    p.add_argument('--no-audio',action='store_true')
    a=p.parse_args()
    if not a.no_audio:
        import sounddevice
    adb=str(a.scrcpy_dir/'adb.exe')
    server=a.scrcpy_dir/'scrcpy-server'
    if not server.is_file(): raise FileNotFoundError(server)
    base=[adb,'-s',a.serial]
    def run(*args): return subprocess.check_output(base+list(args),text=True,stdin=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=0x08000000).strip()
    scid=secrets.token_hex(4)
    scid=f'{int(scid,16)&0x7fffffff:08x}'
    remote='/data/local/tmp/pocketdroid-server.jar'
    proc=sock=fb=control=audio=None
    audio_thread=None
    worker=pub=None; stop=threading.Event(); state={}
    port=None
    try:
        run('push',str(server),remote)
        port=int(run('forward','tcp:0','localabstract:scrcpy_'+scid))
        proc=subprocess.Popen(base+['shell',f'CLASSPATH={remote}','app_process','/','com.genymobile.scrcpy.Server',a.version,f'scid={scid}','tunnel_forward=true','audio=false' if a.no_audio else 'audio=true','audio_codec=raw','control=true','video_codec=h264','max_size=1024',f'max_fps={a.fps}',f'video_bit_rate={a.bitrate*1000000}','raw_stream=true','cleanup=false'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if proc.poll() is not None: raise RuntimeError('scrcpy server exited; check its output above')
            try:
                sock=socket.create_connection(('127.0.0.1',port),timeout=1)
                if not a.no_audio:
                    audio=socket.create_connection(('127.0.0.1',port),timeout=2)
                control=socket.create_connection(('127.0.0.1',port),timeout=2)
                sock.settimeout(3)
                first=sock.recv(65536)
                if first: break
            except OSError: pass
            if sock: sock.close(); sock=None
            if control: control.close(); control=None
            if audio: audio.close(); audio=None
            time.sleep(.2)
        else: raise RuntimeError('No video data from scrcpy server')
        sock.settimeout(None)
        if a.stop_file:
            def watch_stop():
                while not stop.wait(.1):
                    if a.stop_file.exists():
                        try: sock.shutdown(socket.SHUT_RDWR)
                        except OSError: pass
                        return
            threading.Thread(target=watch_stop,daemon=True).start()
        control.settimeout(1)
        if audio:
            audio.settimeout(None)
            audio_thread=threading.Thread(target=audio_worker,args=(audio,stop),daemon=True)
            audio_thread.start()
        worker=threading.Thread(target=touch_worker,args=(control,state,stop),daemon=True)
        worker.start()
        print('Touch: 7 display, 8 control mode, 9 Home, middle click touch/swipe, right click Back.',flush=True)
        fb=mmap.mmap(-1,SIZE,tagname=r'Local\GTA6_VPhone_FB',access=mmap.ACCESS_WRITE)
        seq=struct.unpack_from('<I',fb,12)[0]
        struct.pack_into('<III',fb,0,MAGIC,W,H)
        pub=threading.Thread(target=publisher,args=(fb,state,stop),daemon=True); pub.start()
        codec=av.CodecContext.create('h264','r')
        canvas=np.zeros((H,W,4),dtype=np.uint8); canvas[:,:,3]=255
        count=0; start=time.monotonic()
        print('Headless video connected. No preview window. Ctrl+C to stop.',flush=True)
        data=first
        while data:
            for packet in codec.parse(data):
                for frame in codec.decode(packet):
                    img=frame.to_ndarray(format='bgra')
                    h,w=img.shape[:2]; state['dims']=(w,h)
                    canvas=cv2.resize(img,(W,H),interpolation=cv2.INTER_LINEAR)
                    state['frame']=(canvas,(0,0,W,H))
                    count+=1
                    now=time.monotonic()
                    if now-start>=2:
                        print(f'{count/(now-start):.1f} fps | source {w}x{h}',flush=True)
                        count=0; start=now
            data=sock.recv(65536)
        print('Video stream ended.')
    finally:
        stop.set()
        if audio:
            try: audio.shutdown(socket.SHUT_RDWR)
            except OSError: pass
            audio.close()
        if audio_thread: audio_thread.join(timeout=2)
        if worker: worker.join(timeout=2)
        if pub: pub.join(timeout=2)
        if control: control.close()
        if sock: sock.close()
        if fb: fb.close()
        if proc and proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=3)
        if port is not None: subprocess.run(base+['forward','--remove',f'tcp:{port}'],check=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('\nStopped.')
