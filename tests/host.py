import os,subprocess,concurrent.futures as cf
S='/tmp/ds/dsm/desmume/src'; C='/tmp/and/MPDSRendererGTLO/app/src/main/cpp'
srcs=[S+'/'+p for p in open('/tmp/and/sources.txt').read().split()]
srcs+=[S+'/utils/colorspacehandler/colorspacehandler_SSE2.cpp'] if 0 else []
srcs+=[C+'/core.cpp',C+'/stubs.cpp',C+'/render.cpp','/tmp/and/render_test.cpp']
fl=['-O2','-w','-DTARGET_INTERFACE','-DHOST_64','-I'+S,'-I'+S+'/libretro-common/include','-I'+S+'/frontend','-I'+C,'-I'+C+'/shim']
os.makedirs('ho',exist_ok=True)
def one(p):
    o='ho/'+p.replace('/','_')+'.o'
    if os.path.exists(o) and p.startswith(S): return
    c=['gcc','-std=gnu11'] if p.endswith('.c') else ['g++','-std=gnu++14']
    r=subprocess.run(c+fl+['-c',p,'-o',o],capture_output=True,text=True)
    if r.returncode: return p+'\n'+'\n'.join([l for l in r.stderr.splitlines() if 'error' in l][:4])
with cf.ThreadPoolExecutor(os.cpu_count()) as ex: bad=[x for x in ex.map(one,srcs) if x]
print(len(bad),'failed'); print('\n'.join(bad[:4]))
if not bad:
    r=subprocess.run('g++ ho/*.o -o rt -lz -lpthread',shell=True,capture_output=True,text=True); print('\n'.join(r.stderr.splitlines()[:8]))
