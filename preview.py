from dataclasses import replace
from pathlib import Path
import hashlib, subprocess
from core import binary, make_command

def proxy(s, width, cache):
    p=Path(s.path); key=hashlib.sha256(repr((str(p.resolve()),p.stat().st_mtime_ns,p.stat().st_size,s.video,s.audio,width)).encode()).hexdigest()
    out=cache/(key+'.mp4'); tmp=cache/(key+'.part.mp4')
    if not out.exists():
        cmd=[binary('ffmpeg'),'-v','error','-y','-i',s.path,'-map',f'0:{s.video}']
        if s.audio is not None:cmd+=['-map',f'0:{s.audio}']
        cmd+=['-vf',f'scale=trunc(iw*sar/2)*2:ih,setsar=1,scale={width}:{width*9//16}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{width*9//16}:(ow-iw)/2:(oh-ih)/2','-c:v','libx264','-preset','ultrafast','-crf','25','-c:a','aac',str(tmp)]
        subprocess.run(cmd,check=True);tmp.replace(out)
    return replace(s,path=str(out),video=0,audio=1 if s.audio is not None else None,video_start=0,audio_start=s.audio_start-s.video_start)
