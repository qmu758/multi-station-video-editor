from core import seconds
"""ARIB TOT/TDT and audio correlation. Offsets are relative to reference video start."""
import datetime as dt
import subprocess
import numpy as np
from scipy.signal import correlate, correlation_lags
from core import binary

def clock(path, video_start=0, pcr_pid=None):
    # Associate first valid TOT/TDT with nearby PCR. PCR PID must be unambiguous.
    with open(path,'rb') as f:
        head=f.read(204*10)
        candidates=[(size,off) for size in (188,192,204) for off in range(size) if all(off+i*size<len(head) and head[off+i*size]==71 for i in range(5))]
        if not candidates: raise ValueError('TS packet sync not found')
        size,off=candidates[0]; f.seek(off)
        pcr={}; first={}; pending=None
        for _ in range(600000):
            p=f.read(size)[:188]
            if len(p)<188:break
            if p[0]!=71:continue
            pid=((p[1]&31)<<8)|p[2]; af=(p[3]>>4)&3; pos=4
            if af&2:
                n=p[4];pos=5+n
                if n>=7 and p[5]&16:
                    b=p[6:12];v=((b[0]<<25)|(b[1]<<17)|(b[2]<<9)|(b[3]<<1)|(b[4]>>7))/90000
                    
                    if pcr_pid is None or pid==pcr_pid:pcr[pid]=v;first.setdefault(pid,v)
            if pid==20 and af&1 and p[1]&64 and pos<188:
                pos+=1+p[pos]; sec=p[pos:]
                if len(sec)>=8 and sec[0] in (0x70,0x73):
                    try:
                        mjd=int.from_bytes(sec[3:5],'big'); hh,mm,ss=[int(f'{x:02x}') for x in sec[5:8]]
                        stamp=(dt.datetime(1858,11,17,tzinfo=dt.timezone(dt.timedelta(hours=9)))+dt.timedelta(days=mjd,hours=hh,minutes=mm,seconds=ss)).timestamp()
                        if len(pcr)==1:
                            v=next(iter(pcr.values())); delta=(v-video_start+47721.8588)%95443.7177-47721.8588
                            return stamp-delta
                        if len(pcr)>1:raise ValueError('複数PCR PID: TOT同期は単一サービスTSで使用してください')
                    except (OverflowError,TypeError):continue
    raise ValueError('TOT/TDTとPCRを取得できません')

def pcm(s,start,length):
    if s.audio is None:raise ValueError('音声なし')
    cmd=[binary('ffmpeg'),'-v','error','-ss',seconds(max(0,start)),'-i',s.path,'-map',f'0:{s.audio}','-t',seconds(length),'-ac','1','-ar','8000','-f','f32le','pipe:1']
    return np.frombuffer(subprocess.check_output(cmd,timeout=180),dtype='<f4').astype(np.float64)

def match(ref,target,maxlag,rate=8000):
    # Fixed reference window, search target; normalized sliding correlation.
    ref=ref-ref.mean(); n=len(ref)
    if n<rate or len(target)<n or np.linalg.norm(ref)<1e-6:raise ValueError('音声が短いか無音です')
    c=correlate(target,ref,mode='valid',method='fft'); sums=np.r_[0,np.cumsum(target)]; sq=np.r_[0,np.cumsum(target**2)]; energy=sq[n:]-sq[:-n]-(sums[n:]-sums[:-n])**2/n
    scores=c/(np.linalg.norm(ref)*np.sqrt(np.maximum(energy,1e-12))); i=int(np.argmax(scores));return i/rate,float(np.clip(scores[i],0,1))
