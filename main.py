import json, os, re, sys, time
from pathlib import Path
from PySide6.QtCore import Qt,QProcess,QTimer
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,QPushButton,QLabel,QTableWidget,QTableWidgetItem,QFileDialog,QMessageBox,QComboBox,QDoubleSpinBox,QSpinBox,QLineEdit,QProgressBar,QPlainTextEdit,QGroupBox,QHeaderView,QInputDialog)
from core import Project,Source,probe,stream_choices,make_command,LAYOUTS,EXTENSIONS

class Window(QMainWindow):
 def __init__(self):
  super().__init__();self.setWindowTitle('Multi Station Video Editor — Milestone 1');self.resize(1320,780)
  self.project=Project();self.process=None;self.info={};self.started=0;self.total=0;self.output='';self.buffer=''
  root=QWidget();self.setCentralWidget(root);outer=QVBoxLayout(root)
  buttons=QHBoxLayout();outer.addLayout(buttons)
  for name,fn in [('動画を追加',self.add),('選択局を削除',self.remove),('プロジェクト保存',self.save),('プロジェクト読込',self.load),('MP4出力開始',self.export),('キャンセル',self.cancel)]:
   b=QPushButton(name);b.clicked.connect(fn);buttons.addWidget(b)
  mid=QHBoxLayout();outer.addLayout(mid,1)
  left=QVBoxLayout();mid.addLayout(left,3)
  self.table=QTableWidget(0,8);self.table.setHorizontalHeaderLabels(['放送局','ファイル','映像stream','音声stream','オフセット(秒)','音量','ミュート','位置(0〜8)']);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
  left.addWidget(self.table)
  note=QLabel('同期：正のオフセットは遅延、負は先頭をカット。各行を直接編集できます。\n映像・音声streamはFFprobeのグローバルindex。');left.addWidget(note)
  self.grid=QGridLayout();left.addLayout(self.grid)
  right=QVBoxLayout();mid.addLayout(right,1)
  form=QFormLayout();right.addLayout(form)
  self.res=QComboBox();self.res.addItems(['1280x720','1920x1080','2560x1440','3840x2160']);self.res.setCurrentText('1920x1080');form.addRow('出力解像度',self.res)
  self.layout=QComboBox();self.layout.addItems(['自動','1x1','2x1','3x1','2x2','3x2','3x3']);form.addRow('行×列',self.layout)
  self.fps=QSpinBox();self.fps.setRange(1,60);self.fps.setValue(30);form.addRow('出力fps',self.fps)
  self.duration=QDoubleSpinBox();self.duration.setRange(0,864000);self.duration.setDecimals(2);self.duration.setSuffix(' 秒（0=自動）');form.addRow('出力時間',self.duration)
  self.vbit=QLineEdit('8M');form.addRow('映像ビットレート',self.vbit)
  self.abit=QLineEdit('192k');form.addRow('音声ビットレート',self.abit)
  right.addWidget(QLabel('Milestone 1：分割図は配置確認用です。\n動画再生プレビューはMilestone 2で実装します。'))
  right.addStretch()
  self.progress=QProgressBar();outer.addWidget(self.progress)
  self.status=QLabel('待機中');outer.addWidget(self.status)
  self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(155);outer.addWidget(self.log)
  self.refresh()
 def error(self,e): QMessageBox.critical(self,'エラー',str(e));self.log.appendPlainText(str(e))
 def add(self):
  paths,_=QFileDialog.getOpenFileNames(self,'TS/動画を選択','','動画 (*.ts *.m2ts *.mts *.mpg *.mpeg *.mp4 *.mkv)')
  for path in paths:
   if len(self.project.sources)>=9: self.error('最大9局です');break
   try:
    data=probe(path);vs=stream_choices(data,'video');aus=stream_choices(data,'audio')
    if not vs: raise ValueError('映像ストリームがありません')
    station,ok=QInputDialog.getText(self,'放送局名','放送局名:',text=Path(path).stem)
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
   s.station=value(0);s.video=int(value(2));s.audio=None if value(3).lower() in ('','none','なし') else int(value(3));s.offset=float(value(4));s.volume=float(value(5));s.mute=value(6).lower() in ('1','true','yes','はい','on');s.slot=int(value(7))
   if not Path(s.path).is_file():raise FileNotFoundError(s.path)
   info=self.info.get(s.path) or probe(s.path)
   if s.video not in [v['index'] for v in stream_choices(info,'video')]:raise ValueError(f'{s.station}: 映像streamが不正')
   if s.audio is not None and s.audio not in [a['index'] for a in stream_choices(info,'audio')]:raise ValueError(f'{s.station}: 音声streamが不正')
  self.project.width,self.project.height=map(int,self.res.currentText().split('x'))
  self.project.rows,self.project.cols=(0,0) if self.layout.currentText()=='自動' else map(int,self.layout.currentText().split('x'))
  self.project.fps=self.fps.value();self.project.duration=self.duration.value();self.project.video_bitrate=self.vbit.text();self.project.audio_bitrate=self.abit.text()
  self.draw()
 def refresh(self):
  self.table.setRowCount(len(self.project.sources))
  for i,s in enumerate(self.project.sources):
   for col,val in enumerate([s.station,Path(s.path).name,s.video,s.audio if s.audio is not None else 'なし',s.offset,s.volume,'はい' if s.mute else 'いいえ',s.slot]):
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
   self.res.setCurrentText(f'{self.project.width}x{self.project.height}');self.layout.setCurrentText(f'{self.project.rows}x{self.project.cols}' if self.project.rows else '自動');self.fps.setValue(self.project.fps);self.duration.setValue(self.project.duration);self.vbit.setText(self.project.video_bitrate);self.abit.setText(self.project.audio_bitrate);self.refresh()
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
