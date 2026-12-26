"""The resize cursor stays at the edges of a window. On an X screen: ROOT=project python3 test_cursor.py fe|tm|st"""
import os,sys,time
kind=sys.argv[1]; root=os.environ['ROOT']
sys.path.insert(0,root+{'fe':'/file-explorer','tm':'/task-manager','st':'/settings'}[kind])
if kind=='fe':
    from explorer.app import create_app; app=create_app(['x']); from explorer.window import open_window; w=open_window(['/usr/share'],[])
elif kind=='tm':
    from taskman.app import create_app; app=create_app(['x']); from taskman import window as m; w=m.TaskManager()
else:
    from winsettings.app import create_app; app=create_app(['x']); from winsettings.window import SettingsWindow; w=SettingsWindow('home')
from PyQt5.QtCore import Qt,QPoint
from PyQt5.QtTest import QTest
from Xlib import X,display
from Xlib.ext import xtest
d=display.Display(); w.show(); w.move(60,40); w.resize(1150,760); QTest.qWait(1500)
k=w.devicePixelRatioF(); bad=[]; R=(Qt.SizeHorCursor,Qt.SizeVerCursor,Qt.SizeFDiagCursor,Qt.SizeBDiagCursor)
m=w.shadow; W,H=w.width(),w.height(); seen=0
def mv(x,y):
    g=w.mapToGlobal(QPoint(int(x),int(y))); xtest.fake_input(d,X.MotionNotify,x=int(g.x()*k),y=int(g.y()*k)); d.sync(); QTest.qWait(25)
for name,a,b in (('left',(m-3,H*.5),(1,0)),('right',(W-m+2,H*.55),(-1,0)),('bottom',(W*.5,H-m+2),(0,-1)),('top',(W*.45,m-3),(0,1)),('corner',(W-m+1,H-m+1),(-1,-1))):
    for step in (0,0,12,40,90,200):
        x,y=a[0]+b[0]*step,a[1]+b[1]*step; mv(x,y)
        t=app.widgetAt(w.mapToGlobal(QPoint(int(x),int(y)))); s=t.cursor().shape() if t else None
        if step==0: seen+= s in R
        elif s in R: bad.append((name,step,type(t).__name__))
print(kind,'edges seen',seen,'BAD' if bad else 'ok',bad); sys.stdout.flush(); os._exit(bool(bad))
