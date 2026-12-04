"""Milestone 1: non-destructive FFmpeg project and rendering core."""
from __future__ import annotations
import json, math, os, re, shutil, subprocess
from dataclasses import dataclass, asdict, field
from pathlib import Path

EXTENSIONS={'.ts','.m2ts','.mts','.mpg','.mpeg','.mp4','.mkv'}
LAYOUTS={1:(1,1),2:(1,2),3:(1,3),4:(2,2),5:(2,3),6:(2,3),7:(3,3),8:(3,3),9:(3,3)}

def seconds(value):
    value=float(value)
    if not math.isfinite(value): raise ValueError("時間は有限の数値で指定してください")
    return f"{value:.6f}"

def station_name(info, video, path):
    name=next((v.get("tags",{}).get("service_name") for v in info.get("programs",[]) if any(x["index"]==video for x in v.get("streams",[])) and v.get("tags",{}).get("service_name")), "")
    if not name or "\ufffd" in name or any(ord(c)<32 for c in name):
        return Path(path).stem
    return name

def binary(name):
    local=Path(__file__).parent/'ffmpeg'/f'{name}.exe'
    return str(local) if local.exists() else (shutil.which(name) or name)

def probe(path):
    p=subprocess.run([binary('ffprobe'),'-v','error','-show_programs','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
    if p.returncode: raise RuntimeError(p.stderr.strip() or 'ffprobe failed')
    return json.loads(p.stdout)

@dataclass
class Source:
    path:str
    station:str
    video:int=0  # FFprobe global stream index
    audio:int|None=None
    offset:float=0.0 # positive: delay this station on output timeline
    volume:float=1.0
    mute:bool=False
    slot:int=0
    duration:float=0.0
    video_start:float=0.0
    audio_start:float=0.0
    audio_adjust:float=0.0

@dataclass
class Project:
    sources:list[Source]=field(default_factory=list)
    width:int=1920
    height:int=1080
    rows:int=0
    cols:int=0
    fps:int|str=30
    duration:float=0.0
    output:str=''
    video_bitrate:str='8M'
    audio_bitrate:str='192k'
    encoder:str='libx264'
    deinterlace:bool=True
    preset:str='medium'
    def save(self,path): Path(path).write_text(json.dumps(asdict(self),ensure_ascii=False,indent=2),encoding='utf-8')
    @classmethod
    def load(cls,path):
        d=json.loads(Path(path).read_text(encoding='utf-8'))
        d['sources']=[Source(**s) for s in d.get('sources',[])]
        return cls(**d)

def stream_choices(info,kind):
    return [s for s in info.get('streams',[]) if s.get('codec_type')==kind]

def _esc_filter_path(s):
    return s.replace('\\','\\\\').replace(':','\\:').replace("'","\\'")

def make_command(project:Project,output:str):
    sources=project.sources
    if not 1<=len(sources)<=9: raise ValueError('1～9局を指定してください')
    paths={str(Path(s.path).resolve()).casefold() for s in sources}
    if str(Path(output).resolve()).casefold() in paths: raise ValueError('入力ファイルへの上書きは禁止です')
    if len({s.slot for s in sources})!=len(sources): raise ValueError('配置位置が重複しています')
    rows,cols=(project.rows,project.cols) if project.rows and project.cols else LAYOUTS[len(sources)]
    if rows*cols<len(sources) or rows*cols>9: raise ValueError('レイアウトのマス数が不正です')
    if any(s.slot<0 or s.slot>=rows*cols for s in sources): raise ValueError('配置位置が範囲外です')
    w,h=project.width,project.height
    if w%2 or h%2: raise ValueError('出力解像度は偶数にしてください')
    cw=(w//cols)//2*2; ch=(h//rows)//2*2
    # normalize each input's PTS before offset; negative offsets trim at the beginning.
    cmd=[binary('ffmpeg'),'-hide_banner','-filter_complex_threads','2','-y','-nostdin','-progress','pipe:1','-nostats']
    for s in sources: cmd+=['-fflags','+genpts+discardcorrupt','-i',s.path]
    duration=project.duration or min(s.duration+s.offset for s in sources)
    if duration<=0: raise ValueError('出力時間を指定してください')
    parts=[]; cell_names=[]; audio_names=[]
    for i,s in enumerate(sources):
        v=f'v{i}'; a=f'a{i}'
        parts.append(f'[{i}:{s.video}]settb=AVTB,setpts=PTS-STARTPTS,trim=start={seconds(max(0,-s.offset))},setpts=PTS-STARTPTS,{('bwdif=mode=send_frame:deint=interlaced,' if project.deinterlace else '')}fps={project.fps},scale=w=trunc(iw*sar/2)*2:h=ih,setsar=1,scale={cw}:{ch}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=bicubic,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p,tpad=start_duration={seconds(max(0,s.offset))}:color=black,trim=duration={seconds(duration)}[{v}]')
        cell_names.append((s.slot,v))
        if s.audio is not None and not s.mute:
            # asetpts + aresample first; volume before mixing. apad fills short clips.
            parts.append(f'[{i}:{s.audio}]asetpts=PTS-STARTPTS,aresample=48000:async=1,atrim=start={seconds(max(0,-(s.offset+s.audio_start-s.video_start+s.audio_adjust)))},asetpts=PTS-STARTPTS,adelay={round(max(0,s.offset+s.audio_start-s.video_start+s.audio_adjust)*1000)}:all=1,volume={max(0,s.volume):.4f},aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=duration={seconds(duration)}[{a}]')
            audio_names.append(a)
    # Base black canvas and overlay in fixed positions. Empty cells remain black.
    parts.append(f'color=c=black:s={w}x{h}:r={project.fps}:d={seconds(duration)},format=yuv420p[base]')
    prev='base'
    for k,(slot,v) in enumerate(cell_names):
        nextname=f'comp{k}'
        parts.append(f'[{prev}][{v}]overlay=x={(slot%cols)*cw}:y={(slot//cols)*ch}:eof_action=pass:shortest=0[{nextname}]')
        prev=nextname
    if audio_names:
        if len(audio_names)==1: parts.append(f'[{audio_names[0]}]anull[aout]')
        else: parts.append(''.join(f'[{a}]' for a in audio_names)+f'amix=inputs={len(audio_names)}:duration=longest:normalize=1,alimiter=limit=0.95[aout]')
    cmd+=['-filter_complex',';'.join(parts),'-map',f'[{prev}]']
    if audio_names: cmd+=['-map','[aout]','-c:a','aac','-b:a',project.audio_bitrate]
    else: cmd+=['-an']
    cmd+=['-c:v',project.encoder]+(['-preset',project.preset] if project.encoder in ('libx264','libx265') else [])+['-b:v',project.video_bitrate,'-pix_fmt','yuv420p','-t',seconds(duration),'-movflags','+faststart',output]
    return cmd,duration
