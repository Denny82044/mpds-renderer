import re,os,subprocess,concurrent.futures as cf,sys
S='/tmp/ds/dsm/desmume/src'; I=S+'/frontend/interface'
m=open(I+'/meson.build').read(); m=m[:m.index('if have_jit')]
srcs=[os.path.normpath(os.path.join(I,s)) for s in dict.fromkeys(re.findall(r"'([^']+\.(?:cpp|c))'",m))
      if not re.search(r'interface\.cpp|draw_sdl|posix|_SSE2|OGL',s)]+[S+'/mic.cpp']
fl=['-O3','-w','-DTARGET_INTERFACE','-DHOST_64','-I'+S,'-I'+S+'/libretro-common/include','-I'+S+'/frontend','-I/tmp/and/cpp','-I/tmp/and/cpp/shim','-MMD']
os.makedirs('o',exist_ok=True)
def one(p):
    o='o/'+p.replace('/','_')+'.o'
    if os.path.exists(o) and not p.startswith('/tmp/and'): return
    c=['aarch64-linux-gnu-gcc','-std=gnu11'] if p.endswith('.c') else ['aarch64-linux-gnu-g++','-std=gnu++14']
    r=subprocess.run(c+fl+['-c',p,'-o',o],capture_output=True,text=True)
    if r.returncode: return p+'\n'+'\n'.join([l for l in r.stderr.splitlines() if 'error' in l][:4])
allsrc=srcs+['/tmp/and/cpp/'+n for n in ('core.cpp','bench.cpp','main_test.cpp','stubs.cpp')]
with cf.ThreadPoolExecutor(os.cpu_count()) as ex: bad=[x for x in ex.map(one,allsrc) if x]
print(len(allsrc),'sources,',len(bad),'failed'); print('\n'.join(bad[:6]))
if not bad:
    r=subprocess.run('aarch64-linux-gnu-g++ -static o/*.o -o t -lz -lpthread 2>&1 | grep -oE "undefined reference to .*" | sort | uniq -c | head -20',shell=True,capture_output=True,text=True); print(r.stdout)
open('sources.txt','w').write('\n'.join(os.path.relpath(p,S) for p in srcs))
