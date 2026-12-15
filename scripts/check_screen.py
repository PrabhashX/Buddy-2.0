"""Exercise the actual 800 x 480 Tk layout without connecting devices."""
import sys
import tempfile
import tkinter as tk
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from buddy.runtime import Runtime
from buddy.panel import Panel

def test(preview):
    with tempfile.TemporaryDirectory() as td:
        root=tk.Tk()
        root.attributes("-alpha",0)
        app=Runtime(data=td)
        try:
            panel=Panel(root,app.act,preview=preview)
            for face in ("happy","idle","curious","listening"):
                s=app.state()
                s["face"]=face
                panel.update(s)
                root.update()
                panel.update(s)
                assert root.winfo_reqwidth()<=800,(face,root.winfo_reqwidth())
                assert panel.canvas.winfo_height()>=135
                assert len(panel.canvas.find_all())>=12
            app.act("game","relay")
            for symbol in ("thumb","victory","fist"):
                app.act("relay_pick",symbol)
            panel.update(app.state())
            root.update()
            print("PASS", "preview" if preview else "operator", root.winfo_width(), root.winfo_height(),
                  "requested width",root.winfo_reqwidth(), "face height",panel.canvas.winfo_height())
        finally:
            app.close()
            root.destroy()
if __name__=="__main__":
    test(True)
    test(False)
