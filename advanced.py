from core import seconds
"""Bounded preview and visual matching; all positions in seconds."""
import subprocess
import numpy as np
from core import binary

def frames(s,start,length,rate=30):
    cmd=[binary('ffmpeg'),'-v','error','-ss',seconds(max(0,start)),'-i',s.path,'-map',f'0:{s.video}','-an','-t',seconds(length),'-vf',f'bwdif=mode=send_frame:deint=interlaced,fps={rate},scale=96:54,setsar=1,crop=64:32:16:11,format=gray','-threads','1','-f','rawvideo','pipe:1']
    raw=subprocess.check_output(cmd,timeout=120)
    return np.frombuffer(raw,np.uint8).reshape(-1,32*64).astype(np.float32)

def visual_match(ref,target):
    if len(ref)<3 or len(target)<len(ref):raise ValueError('映像解析範囲が不足しています')
    def norm(x):
        x=x-x.mean(axis=1,keepdims=True);return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1)
    r,t=norm(ref),norm(target)
    scores=np.array([np.mean(np.sum(r*t[i:i+len(r)],axis=1)) for i in range(len(t)-len(r)+1)])
    i=int(scores.argmax()); other=np.delete(scores,np.arange(max(0,i-2),min(len(scores),i+3)))
    return i,float(scores[i]),float(scores[i]-other.max()) if len(other) else 0.

def encoders():
    available=['libx264']
    for name in ('libx265','h264_nvenc','hevc_nvenc','h264_qsv','hevc_qsv','h264_amf','hevc_amf'):
        try:
            p=subprocess.run([binary('ffmpeg'),'-v','error','-f','lavfi','-i','color=s=128x128:r=30','-frames:v','2','-c:v',name,'-f','null','-'],capture_output=True,timeout=12)
            if p.returncode==0:available.append(name)
        except (OSError,subprocess.TimeoutExpired):pass
    return available
