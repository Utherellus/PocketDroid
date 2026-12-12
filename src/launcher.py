import sys, os, pathlib, subprocess, tkinter as tk, json, tempfile, time, threading, shutil, uuid
from tkinter import ttk, filedialog, messagebox
ROOT=pathlib.Path(sys.executable).parent if getattr(sys,'frozen',False) else pathlib.Path(__file__).resolve().parent.parent
if len(sys.argv)>1 and sys.argv[1]=='--bridge':
    if sys.stdout is None:
        sys.stdout=open(pathlib.Path(os.environ["LOCALAPPDATA"])/"PocketDroid"/"bridge.log","a",encoding="utf-8",buffering=1)
        sys.stderr=sys.stdout
    import bridge
    sys.argv=[sys.argv[0]]+sys.argv[2:]
    bridge.main(); sys.exit(0)
DATA=pathlib.Path(os.environ.get('LOCALAPPDATA',str(pathlib.Path.home())))/'PocketDroid'; DATA.mkdir(parents=True,exist_ok=True)
CONFIG=DATA/'config.json'; LOG=DATA/'bridge.log'
try: cfg=json.loads(CONFIG.read_text())
except (OSError,ValueError): cfg={}
root=tk.Tk(); root.title('PocketDroid 1.0.0'); root.geometry('650x480'); root.minsize(600,450)
style=ttk.Style(); style.theme_use('clam')
frame=ttk.Frame(root,padding=22); frame.pack(fill='both',expand=True); frame.columnconfigure(0,weight=1)
vodka=tk.StringVar(value=cfg.get('vodka','')); serial=tk.StringVar(); audio=tk.BooleanVar(value=cfg.get('audio',True)); fps=tk.StringVar(value=str(cfg.get('fps',60))); bitrate=tk.StringVar(value=str(cfg.get('bitrate',8))); status=tk.StringVar(value='Connect your Android phone and authorize USB debugging.')
proc=None; stopfile=None; stopping=False
adb=ROOT/'scrcpy'/'adb.exe'; dll=ROOT/'PocketDroid.dll'
def save(): CONFIG.write_text(json.dumps(dict(vodka=vodka.get(),audio=audio.get(),fps=fps.get(),bitrate=bitrate.get()),indent=2))
def browse():
    p=filedialog.askdirectory();
    if p: vodka.set(p); save()
def target():
    p=pathlib.Path(vodka.get())
    if not vodka.get() or not (p/'vodka.exe').is_file(): raise ValueError('Select the folder containing vodka.exe.')
    return p/'mods'/'PocketDroid.dll'
def install():
    try:
        t=target(); t.parent.mkdir(exist_ok=True)
        if t.exists() and t.read_bytes()!=dll.read_bytes():
            if not messagebox.askyesno('Replace mod?', 'Close the game first. Replace existing PocketDroid.dll? A backup will be saved.'): return
            shutil.copy2(t,t.with_name('PocketDroid.backup-'+uuid.uuid4().hex[:8]+'.dll.bak'))
        shutil.copy2(dll,t); save(); status.set('Mod installed. Launch VODKA separately.')
    except Exception as e: messagebox.showerror('Install failed',str(e))
def uninstall():
    try:
        t=target()
        if t.exists() and messagebox.askyesno('Remove mod','Close the game first. Remove PocketDroid.dll?'): t.unlink(); status.set('Mod removed.')
    except Exception as e: messagebox.showerror('Remove failed',str(e))
def refresh():
    def job():
        try:
            out=subprocess.check_output([str(adb),'devices','-l'],text=True,timeout=12,stdin=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=0x08000000)
            devices=[l.split()[0] for l in out.splitlines()[1:] if len(l.split())>=2 and l.split()[1]=='device']
            def done():
                combo['values']=devices
                if serial.get() not in devices: serial.set(devices[0] if devices else '')
                status.set(f'{len(devices)} authorized device(s).' if devices else 'No authorized device. Check USB debugging and phone prompt.')
            root.after(0,done)
        except Exception as e: root.after(0,lambda msg=str(e):status.set(msg))
    threading.Thread(target=job,daemon=True).start()
def start():
    global proc,stopfile,stopping
    if proc and proc.poll() is None: return
    try:
        if not serial.get(): raise ValueError('Select an authorized Android device.')
        if not (ROOT/'scrcpy'/'scrcpy-server').is_file(): raise ValueError('Missing bundled scrcpy-server.')
        if not 1<=int(bitrate.get())<=30: raise ValueError('Bitrate must be 1–30 Mbps.')
        save(); stopfile=DATA/('stop-'+uuid.uuid4().hex); stopping=False
        cmd=([sys.executable,'--bridge'] if getattr(sys,'frozen',False) else [sys.executable,str(ROOT/'src'/'launcher.py'),'--bridge'])+['--scrcpy-dir',str(ROOT/'scrcpy'),'--serial',serial.get(),'--fps',fps.get(),'--bitrate',bitrate.get(),'--stop-file',str(stopfile)]
        if not audio.get(): cmd+=['--no-audio']
        with LOG.open('w',encoding='utf-8') as log: proc=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=0x08000000)
        status.set('Bridge starting. Open game phone and press 7.'); startbtn.config(state='disabled')
    except Exception as e: messagebox.showerror('Start failed',str(e))
def stop():
    global stopping
    if proc and proc.poll() is None and not stopping:
        stopping=True; stopfile.touch(); status.set('Stopping bridge…')
        root.after(20000,lambda child=proc: child.terminate() if stopping and proc is child and child.poll() is None else None)
def poll():
    global proc,stopping
    if proc and proc.poll() is not None:
        code=proc.returncode; proc=None; stopping=False; startbtn.config(state='normal'); status.set(f'Bridge stopped (exit {code}). See log for details.')
        if stopfile: stopfile.unlink(missing_ok=True)
    root.after(500,poll)
def close():
    if proc and proc.poll() is None:
        stop(); root.after(500,close)
    else: root.destroy()
ttk.Label(frame,text='PocketDroid',font=('Segoe UI',25,'bold')).grid(row=0,column=0,sticky='w'); ttk.Label(frame,text='Your Android phone, inside the game.').grid(row=1,column=0,sticky='w',pady=(0,18))
ttk.Label(frame,text='VODKA folder').grid(row=2,column=0,sticky='w'); r=ttk.Frame(frame); r.grid(row=3,column=0,sticky='ew'); r.columnconfigure(0,weight=1); ttk.Entry(r,textvariable=vodka).grid(row=0,column=0,sticky='ew'); ttk.Button(r,text='Browse',command=browse).grid(row=0,column=1,padx=6)
ttk.Label(frame,text='Android device').grid(row=4,column=0,sticky='w',pady=(12,0)); r=ttk.Frame(frame); r.grid(row=5,column=0,sticky='ew'); r.columnconfigure(0,weight=1); combo=ttk.Combobox(r,textvariable=serial,state='readonly'); combo.grid(row=0,column=0,sticky='ew'); ttk.Button(r,text='Refresh',command=refresh).grid(row=0,column=1,padx=6)
r=ttk.Frame(frame); r.grid(row=6,column=0,sticky='w',pady=16); ttk.Checkbutton(r,text='Audio',variable=audio).pack(side='left'); ttk.Label(r,text='FPS').pack(side='left',padx=(20,4)); ttk.Combobox(r,textvariable=fps,values=['30','60'],width=5,state='readonly').pack(side='left'); ttk.Label(r,text='Mbps').pack(side='left',padx=(20,4)); ttk.Entry(r,textvariable=bitrate,width=5).pack(side='left')
r=ttk.Frame(frame); r.grid(row=7,column=0,sticky='ew'); ttk.Button(r,text='Install mod',command=install).pack(side='left'); ttk.Button(r,text='Uninstall',command=uninstall).pack(side='left',padx=5); startbtn=ttk.Button(r,text='Start bridge',command=start); startbtn.pack(side='left',padx=5); ttk.Button(r,text='Stop',command=stop).pack(side='left'); ttk.Button(r,text='View log',command=lambda:os.startfile(str(LOG)) if LOG.exists() else None).pack(side='left',padx=5)
ttk.Label(frame,text='7 Display  •  8 Touch mode  •  9 Home\nMiddle click / drag: touch  •  Right click: Back').grid(row=8,column=0,sticky='w',pady=18); ttk.Label(frame,textvariable=status,wraplength=570).grid(row=9,column=0,sticky='w'); root.protocol('WM_DELETE_WINDOW',close); root.after(500,poll); root.after(100,refresh); root.mainloop()
