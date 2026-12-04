import json, os, re, sys, time, copy, tempfile, subprocess
from PySide6.QtCore import QThread, Signal, QUrl
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QSlider
from sync import clock, pcm, match
from preview import proxy
from advanced import frames, visual_match, encoders
from fractions import Fraction

class Worker(QThread):
 done=Signal(object); failed=Signal(str)
 def __init__(self,fn):super().__init__();self.fn=fn
 def run(self):
  try:self.done.emit(self.fn())
  except Exception as e:self.failed.emit(str(e))

from pathlib import Path
from PySide6.QtCore import Qt,QProcess,QTimer
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,QPushButton,QLabel,QTableWidget,QTableWidgetItem,QFileDialog,QMessageBox,QComboBox,QDoubleSpinBox,QSpinBox,QLineEdit,QProgressBar,QPlainTextEdit,QGroupBox,QHeaderView,QInputDialog)
from core import Project,Source,probe,stream_choices,make_command,LAYOUTS,EXTENSIONS

class Window(QMainWindow):
 def __init__(self):
  super().__init__();self.setWindowTitle('Multi Station Video Editor — Milestone 3');self.resize(1320,780)
  self.project=Project();self.process=None;self.info={};self.started=0;self.total=0;self.output='';self.buffer=''
  root=QWidget();self.setCentralWidget(root);outer=QVBoxLayout(root)
  buttons=QHBoxLayout();outer.addLayout(buttons)
  for name,fn in [('動画を追加',self.add),('選択局を削除',self.remove),('プロジェクト保存',self.save),('プロジェクト読込',self.load),('MP4出力開始',self.export),('キャンセル',self.cancel)]:
   b=QPushButton(name);b.clicked.connect(fn);buttons.addWidget(b)
  mid=QHBoxLayout();outer.addLayout(mid,1)
  left=QVBoxLayout();mid.addLayout(left,3)
  self.table=QTableWidget(0,9);self.table.setHorizontalHeaderLabels(['放送局','ファイル','映像stream','音声stream','オフセット(秒)','音量','ミュート','位置(0〜8)','音声追加補正(秒)']);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
  left.addWidget(self.table)
  note=QLabel('同期：正のオフセットは遅延、負は先頭をカット。各行を直接編集できます。\n映像・音声streamはFFprobeのグローバルindex。');left.addWidget(note)
  self.grid=QGridLayout();left.addLayout(self.grid)
  right=QVBoxLayout();mid.addLayout(right,1)
  form=QFormLayout();right.addLayout(form)
  self.res=QComboBox();self.res.addItems(['1280x720','1920x1080','2560x1440','3840x2160']);self.res.setCurrentText('1920x1080');form.addRow('出力解像度',self.res)
  self.layout=QComboBox();self.layout.addItems(['自動','1x1','2x1','3x1','2x2','3x2','3x3']);form.addRow('行×列',self.layout)
  self.fps=QComboBox();self.fps.addItems(['24','25','30000/1001','30','50','60000/1001','60']);self.fps.setCurrentText('30000/1001');form.addRow('出力fps',self.fps)
  self.duration=QDoubleSpinBox();self.duration.setRange(0,864000);self.duration.setDecimals(2);self.duration.setSuffix(' 秒（0=自動）');form.addRow('出力時間',self.duration)
  self.vbit=QLineEdit('8M');form.addRow('映像ビットレート',self.vbit)
  self.abit=QLineEdit('192k');form.addRow('音声ビットレート',self.abit)
  self.quality=QComboBox();self.quality.addItems(['320','480','640']);form.addRow('プロキシ幅',self.quality)
  self.at=QDoubleSpinBox();self.at.setRange(0,864000);self.at.setDecimals(3);form.addRow('確認位置 (秒)',self.at)
  self.span=QComboBox();self.span.addItems(['5','10','30','60']);form.addRow('プレビュー秒数',self.span)
  self.encoder=QComboBox();self.encoder.addItem('libx264');form.addRow('エンコーダー',self.encoder)
  for name,fn in [('GPU検出',self.detect),('映像同期',self.visual),('静止画比較',self.still),('TOT同期',lambda:self.sync(True)),('音声同期',lambda:self.sync(False)),('プレビュー生成',self.preview),('再生 / 停止',self.play),('±1フレーム（前）',lambda:self.step(-1)),('±1フレーム（次）',lambda:self.step(1))]:
   b=QPushButton(name);b.clicked.connect(fn);right.addWidget(b)
  self.video=QVideoWidget();self.video.setMinimumHeight(180);left.addWidget(self.video,1)
  self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio);self.player.setVideoOutput(self.video)
  self.seek=QSlider(Qt.Orientation.Horizontal);left.addWidget(self.seek);self.player.durationChanged.connect(lambda n:self.seek.setRange(0,n));self.player.positionChanged.connect(lambda n:self.seek.setValue(n) if not self.seek.isSliderDown() else None);self.seek.sliderMoved.connect(self.player.setPosition)
  self.cache=Path(tempfile.mkdtemp(prefix='msve-'));self.worker=None
  right.addStretch()
  self.progress=QProgressBar();outer.addWidget(self.progress)
  self.status=QLabel('待機中');outer.addWidget(self.status)
  self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(155);outer.addWidget(self.log)
  self.refresh()
 def task(self,fn,done):
  if self.worker and self.worker.isRunning():return
  self.worker=Worker(fn);self.worker.done.connect(done);self.worker.failed.connect(self.error);self.status.setText('処理中…');self.worker.start()
 def sync(self,tot):
  try:
   self.collect();p=copy.deepcopy(self.project);i=max(0,self.table.currentRow());ref=p.sources[i]
   if not tot:
    t,ok=QInputDialog.getDouble(self,'音声同期','基準局の解析開始秒',30,0,86400,2)
    if not ok:return
    radius,ok=QInputDialog.getDouble(self,'音声同期','探索範囲 ±秒',20,1,120,1)
    if not ok:return
   def run():
    if tot:
     def stamp(s):
      info=probe(s.path);program=next((v for v in info.get('programs',[]) if any(x['index']==s.video for x in v.get('streams',[]))),{})
      return clock(s.path,s.video_start,program.get('pcr_pid'))
     base=stamp(ref);return [(stamp(s)-base+ref.offset,1) for s in p.sources]
    r=pcm(ref,t,10);out=[]
    for s in p.sources:
     if s is ref:out.append((ref.offset,1));continue
     center=t+ref.offset-s.offset;begin=max(0,center-radius);a=pcm(s,begin,10+2*radius);pos,score=match(r,a,radius);out.append((t+ref.offset-begin-pos,score))
    return out
   def done(results):
    msg='\n'.join(f'{s.station}: {v:+.3f} 秒 / '+('TOT概算' if tot else f'相関 {c:.2f}') for s,(v,c) in zip(p.sources,results))
    if QMessageBox.question(self,'同期結果',msg+'\n適用しますか？')==QMessageBox.StandardButton.Yes and self.project.sources==p.sources:
     for s,(v,c) in zip(self.project.sources,results):s.offset=v
     self.refresh()
    self.status.setText('同期解析完了')
   self.task(run,done)
  except Exception as e:self.error(e)
 def detect(self):
  def done(names):
   self.encoder.clear();self.encoder.addItems(names);self.status.setText('エンコーダー検出完了')
  self.task(encoders,done)
 def visual(self):
  try:
   self.collect();p=copy.deepcopy(self.project);ref=p.sources[max(0,self.table.currentRow())];t=self.at.value()
   def run():
    r=frames(ref,t,3);out=[]
    for s in p.sources:
     if s is ref:out.append((s.offset,1.,1.));continue
     begin=max(0,t+ref.offset-s.offset-2);v=frames(s,begin,7);i,score,gap=visual_match(r,v);out.append((t+ref.offset-begin-i/30,score,gap))
    return out
   def done(result):
    msg='\n'.join(f'{s.station}: {v:+.6f} 秒 / 類似度 {c:.3f} / ピーク差 {g:.3f}' for s,(v,c,g) in zip(p.sources,result))
    if QMessageBox.question(self,'映像同期',msg+'\n映像のみ補正し、音声位置を維持しますか？')==QMessageBox.StandardButton.Yes and self.project.sources==p.sources:
     for s,(v,c,g) in zip(self.project.sources,result):s.audio_adjust+=s.offset-v;s.offset=v
     self.refresh()
    self.status.setText('映像同期解析完了')
   self.task(run,done)
  except Exception as e:self.error(e)
 def still(self):self.preview(True)
 def preview(self,still=False):
  try:
   self.collect();p=copy.deepcopy(self.project);cache=self.cache;at=self.at.value();length=0.15 if still else float(self.span.currentText())
   self.player.stop();self.player.setSource(QUrl())
   def run():
    # Seek inputs before decoding, retaining positive delay and A/V adjustment.
    seeks=[]
    for s in p.sources:
     seek=max(0,at-s.offset-abs(s.audio_adjust)-abs(s.audio_start-s.video_start)-1);seeks.append(seek);s.offset+=seek-at
    p.width=960;p.height=540;p.duration=length;p.video_bitrate='2M';p.encoder='libx264';p.preset='ultrafast';out=cache/'preview.mp4';cmd,_=make_command(p,str(out))
    indices=[i for i,x in enumerate(cmd) if x=='-i']
    for i,seek in reversed(list(zip(indices,seeks))):cmd[i:i]=['-ss',str(seek)]
    proc=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=180)
    if proc.returncode:raise RuntimeError(proc.stderr.decode('utf-8','replace')[-5000:])
    return str(out)
   def done(path):self.player.setSource(QUrl.fromLocalFile(path));self.player.play();self.status.setText('短時間プレビュー生成完了')
   self.task(run,done)
  except Exception as e:self.error(e)
 def play(self):
  if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.player.pause()
  else:self.player.play()
 def step(self,d):self.player.pause();self.player.setPosition(max(0,self.player.position()+round(d*1000/float(Fraction(self.fps.currentText())))))
 def closeEvent(self,event):
  if (self.worker and self.worker.isRunning()) or (self.process and self.process.state()!=QProcess.ProcessState.NotRunning):event.ignore();self.status.setText('処理完了後に閉じてください');return
  self.player.stop();self.player.setSource(QUrl());import shutil;shutil.rmtree(self.cache,ignore_errors=True);super().closeEvent(event)
 def error(self,e): self.status.setText('エラー');QMessageBox.critical(self,'エラー',str(e));self.log.appendPlainText(str(e))
 def add(self):
  paths,_=QFileDialog.getOpenFileNames(self,'TS/動画を選択','','動画 (*.ts *.m2ts *.mts *.mpg *.mpeg *.mp4 *.mkv)')
  for path in paths:
   if len(self.project.sources)>=9: self.error('最大9局です');break
   try:
    data=probe(path);vs=stream_choices(data,'video');aus=stream_choices(data,'audio')
    if not vs: raise ValueError('映像ストリームがありません')
    station,ok=QInputDialog.getText(self,'放送局名','放送局名:',text=next((v.get('tags',{}).get('service_name') for v in data.get('programs',[]) if any(x['index']==vs[0]['index'] for x in v.get('streams',[])) and v.get('tags',{}).get('service_name')),Path(path).stem))
    if not ok: continue
    s=Source(path,station or Path(path).stem,vs[0]['index'],aus[0]['index'] if aus else None,slot=len(self.project.sources),duration=float(data.get('format',{}).get('duration',0) or 0))
    self.project.sources.append(s);self.info[path]=data
   except Exception as e:self.error(f'{path}: {e}')
  self.refresh()
 def remove(self):
  idx=self.table.currentRow()
  if idx<0:return
  self.project.sources.pop(idx)
  for i,s in enumerate(self.project.sources):s.slot=i
  self.refresh()
 def collect(self):
  for i,s in enumerate(self.project.sources):
   def value(c):return self.table.item(i,c).text().strip()
   s.station=value(0);s.video=int(value(2));s.audio=None if value(3).lower() in ('','none','なし') else int(value(3));s.offset=float(value(4));s.volume=float(value(5));s.mute=value(6).lower() in ('1','true','yes','はい','on');s.slot=int(value(7));s.audio_adjust=float(value(8))
   if not Path(s.path).is_file():raise FileNotFoundError(s.path)
   info=self.info.get(s.path) or probe(s.path)
   self.info[s.path]=info
   def start(index):
    try:return float(next(v for v in info['streams'] if v['index']==index).get('start_time',0))
    except (ValueError,StopIteration,TypeError):return 0.0
   s.video_start=start(s.video);s.audio_start=start(s.audio)
   if s.video not in [v['index'] for v in stream_choices(info,'video')]:raise ValueError(f'{s.station}: 映像streamが不正')
   if s.audio is not None and s.audio not in [a['index'] for a in stream_choices(info,'audio')]:raise ValueError(f'{s.station}: 音声streamが不正')
  self.project.width,self.project.height=map(int,self.res.currentText().split('x'))
  self.project.rows,self.project.cols=(0,0) if self.layout.currentText()=='自動' else map(int,self.layout.currentText().split('x'))
  self.project.fps=self.fps.currentText();self.project.encoder=self.encoder.currentText();self.project.duration=self.duration.value();self.project.video_bitrate=self.vbit.text();self.project.audio_bitrate=self.abit.text()
  self.draw()
 def refresh(self):
  self.table.setRowCount(len(self.project.sources))
  for i,s in enumerate(self.project.sources):
   for col,val in enumerate([s.station,Path(s.path).name,s.video,s.audio if s.audio is not None else 'なし',f'{s.offset:.6f}',s.volume,'はい' if s.mute else 'いいえ',s.slot,s.audio_adjust]):
    item=QTableWidgetItem(str(val));self.table.setItem(i,col,item)
    if col==1:item.setToolTip(s.path);item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
  self.draw()
 def draw(self):
  while self.grid.count():
   item=self.grid.takeAt(0)
   if item.widget():item.widget().deleteLater()
  n=len(self.project.sources)
  if not n:return
  rows,cols=(self.project.rows,self.project.cols) if self.project.rows and self.project.cols else LAYOUTS[n]
  for slot in range(rows*cols):
   name=next((s.station for s in self.project.sources if s.slot==slot),'（空き）')
   l=QLabel(name);l.setAlignment(Qt.AlignmentFlag.AlignCenter);l.setMinimumHeight(48);l.setStyleSheet('background:#252525;color:white;border:1px solid #777;');self.grid.addWidget(l,slot//cols,slot%cols)
 def save(self):
  try:
   self.collect();path,_=QFileDialog.getSaveFileName(self,'保存','','JSON (*.json)')
   if path:self.project.save(path)
  except Exception as e:self.error(e)
 def load(self):
  path,_=QFileDialog.getOpenFileName(self,'開く','','JSON (*.json)')
  if not path:return
  try:
   self.project=Project.load(path);self.info={}
   for s in self.project.sources:
    if not Path(s.path).is_file():
     replacement,_=QFileDialog.getOpenFileName(self,f'{s.station}: ファイルを再指定',str(Path(path).parent),'動画 (*.ts *.m2ts *.mts *.mpg *.mpeg *.mp4 *.mkv)')
     if replacement:s.path=replacement
   self.res.setCurrentText(f'{self.project.width}x{self.project.height}');self.layout.setCurrentText(f'{self.project.rows}x{self.project.cols}' if self.project.rows else '自動');self.fps.setCurrentText(str(self.project.fps));self.encoder.setCurrentText(self.project.encoder);self.duration.setValue(self.project.duration);self.vbit.setText(self.project.video_bitrate);self.abit.setText(self.project.audio_bitrate);self.refresh()
  except Exception as e:self.error(e)
 def export(self):
  if self.process and self.process.state()!=QProcess.ProcessState.NotRunning:return
  try:
   self.collect();path,_=QFileDialog.getSaveFileName(self,'MP4保存先','','MP4 (*.mp4)')
   if not path:return
   if not path.lower().endswith('.mp4'):path+='.mp4'
   cmd,self.total=make_command(self.project,path)
   self.output=path;self.started=time.monotonic();self.buffer='';self.progress.setValue(0)
   self.process=QProcess(self);self.process.setProgram(cmd[0]);self.process.setArguments(cmd[1:]);self.process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
   self.process.readyReadStandardOutput.connect(self.read_progress);self.process.readyReadStandardError.connect(self.read_error);self.process.finished.connect(self.finished);self.process.errorOccurred.connect(lambda e:self.log.appendPlainText(f'プロセスエラー: {e}'))
   self.log.appendPlainText('エンコード開始: '+path);self.process.start()
  except Exception as e:self.error(e)
 def read_progress(self):
  data=bytes(self.process.readAllStandardOutput()).decode('utf-8','replace')
  for line in data.splitlines():
   if line.startswith('out_time_us=') or line.startswith('out_time_ms='):
    try:
     seconds=int(line.split('=',1)[1])/1e6;ratio=min(1,max(0,seconds/self.total));self.progress.setValue(int(ratio*100));elapsed=time.monotonic()-self.started;remain=elapsed*(1-ratio)/ratio if ratio>0 else 0;self.status.setText(f'{ratio:.1%} / 残り推定 {remain:.0f} 秒')
    except ValueError:pass
 def read_error(self):
  data=bytes(self.process.readAllStandardError()).decode('utf-8','replace');self.buffer+=data
  lines=self.buffer.split('\n');self.buffer=lines.pop()
  for line in lines:
   if line.strip():self.log.appendPlainText(line.rstrip())
 def finished(self,code,status):
  self.read_progress();self.read_error()
  if code==0:self.progress.setValue(100);self.status.setText('完了: '+self.output)
  else:self.status.setText(f'失敗/キャンセル (終了コード {code})。ログを確認してください。')
  Path('multi_station_editor.log').write_text(self.log.toPlainText(),encoding='utf-8')
 def cancel(self):
  if self.process and self.process.state()!=QProcess.ProcessState.NotRunning:
   self.process.terminate();QTimer.singleShot(3000,lambda:self.process.kill() if self.process and self.process.state()!=QProcess.ProcessState.NotRunning else None)

if __name__=='__main__':
 app=QApplication(sys.argv);w=Window();w.show();sys.exit(app.exec())
