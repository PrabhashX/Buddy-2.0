"""Fixed-screen dog face and accessible keyboard/touch controls."""
import math
import time

class Panel:
    def __init__(self,root,send,fullscreen=False,preview=False):
        import tkinter as tk
        self.root,self.send=root,send
        self.state={}
        self.seen_message=None
        self.preview_face=None
        self.preview_until=0.0
        self.camera,self.mirror=tk.BooleanVar(),tk.BooleanVar()
        root.title("BUDDY 2.0  •  your little companion")
        root.option_add("*Button.Background","#FFFFFF")
        root.option_add("*Button.Foreground","#0A416E")
        root.option_add("*Button.activeBackground","#B5E9FF")
        root.option_add("*Button.activeForeground","#063251")
        root.option_add("*Button.relief","flat")
        root.option_add("*Button.font","{DejaVu Sans} -13 bold")
        root.option_add("*Checkbutton.font","{DejaVu Sans} -13")
        root.geometry("800x480")
        root.configure(bg="#E9F8FF")
        root.rowconfigure(0,weight=1)
        root.columnconfigure(0,weight=1)
        if fullscreen:
            root.attributes("-fullscreen",True)
        self.canvas=tk.Canvas(root,bg="#E9F8FF",highlightthickness=0,height=170)
        self.canvas.grid(row=0,column=0,sticky="nsew")
        self.message=tk.Label(root,text="Connecting to BUDDY…",font=("DejaVu Sans",-17,"bold"),wraplength=770,
                              bg="#E9F8FF",fg="#0B3558",justify="center")
        self.message.grid(row=1,column=0,sticky="ew")
        self.status=tk.Label(root,font=("DejaVu Sans",-12),wraplength=780,bg="#E9F8FF",fg="#18557D")
        self.status.grid(row=2,column=0)
        controls=tk.Frame(root,bg="#E9F8FF")
        controls.grid(row=3,column=0,sticky="ew",padx=5,pady=3)
        def button(row,col,text,act,value=None):
            b=tk.Button(controls,text=text,command=lambda:send(act,value),padx=2,pady=5)
            b.grid(row=row,column=col,sticky="nsew",padx=1,pady=1)
            controls.columnconfigure(col,weight=1,uniform="control")
            return b
        for i,t in enumerate(("space","ocean","forest")):
            button(0,i,t.title()+" story","story",t)
        button(0,3,"Pick for me","story")
        self.like=button(0,4,"More like this","vote",True)
        self.skip=button(0,5,"Less like this","vote",False)
        button(1,0,"Simon Says","game","simon")
        button(1,1,"Freeze Dance","game","freeze")
        button(1,2,"Thumb up [T]","gesture","thumb")
        button(1,3,"Release [R]","gesture","release")
        button(1,4,"Repeat story","repeat")
        stop=button(1,5,"STOP [Space]","stop")
        stop.configure(bg="#B02248",fg="white",activebackground="#871933",activeforeground="white")
        relay_launch=tk.Button(controls,text="Secret Story Relay",command=lambda:send("game","relay"))
        relay_launch.configure(bg="#006EC4",fg="white")
        relay_launch.grid(row=2,column=0,columnspan=2,sticky="ew",padx=1,pady=1)
        self.relay_buttons=[]
        for col,label,symbol in ((2,"Thumb / lantern","thumb"),(3,"V / rabbit","victory"),(4,"Fist / pebble","fist")):
            self.relay_buttons.append(button(2,col,label,"relay_pick",symbol))
        self.relay_next=button(2,5,"Continue","relay_next")
        self.relay_next.configure(command=lambda:send("relay_next",self.state.get("relay",{}).get("phase")))
        opts=tk.Frame(root,bg="#E9F8FF")
        opts.grid(row=4,column=0,pady=(0,3))
        self.face_button=None
        if preview:
            for label,face in (("Preview smile","happy"),("Preview surprise","curious"),("Preview neutral","idle")):
                tk.Button(opts,text=label,command=lambda f=face:self.preview(f)).pack(side="left",padx=2)
        else:
            tk.Checkbutton(opts,text="Use camera for games",variable=self.camera,bg="#E9F8FF",
                           command=lambda:send("camera",self.camera.get())).pack(side="left")
            self.face_button=tk.Checkbutton(opts,text="Mirror my facial cues",variable=self.mirror,bg="#E9F8FF",
                                          command=lambda:send("face_opt",self.mirror.get()))
            self.face_button.pack(side="left")
        for key,act,val in (("t","gesture","thumb"),("r","gesture","release"),("p","stop",None),
                            ("<space>","stop",None),("<Escape>","stop",None)):
            def on_key(event,action=act,value=val):
                send(action,value)
                return "break"
            root.bind(key,on_key)

    def preview(self,face):
        self.preview_face=face
        self.preview_until=time.monotonic()+1.5
        self.update(self.state)

    def update(self,state):
        if state:
            self.state=state
        s=self.state
        self.camera.set(bool(s.get("camera")))
        self.mirror.set(bool(s.get("face_opt")))
        if self.face_button is not None:
            self.face_button.configure(state="normal" if self.camera.get() else "disabled")
        for b in (self.like,self.skip):
            b.configure(state="normal" if s.get("can_vote") else "disabled")
        relay=s.get("relay",{})
        for button in self.relay_buttons:
            button.configure(state="normal" if relay.get("phase") in ("teach","guess") else "disabled")
        self.relay_next.configure(text=relay.get("next") or "Continue",state="normal" if relay.get("next") else "disabled")
        msg=s.get("message","Connecting to BUDDY…")
        if msg!=self.seen_message:
            self.message.configure(text=msg,font=("DejaVu Sans",-14 if len(msg)>210 else -17,"bold"))
            self.seen_message=msg
        guard=s.get("safety",{})
        io=s.get("io",{})
        game=s.get("game")
        detail=("    "+game+" "+str(s.get("round",0))+"/3, "+str(s.get("points",0))+" pts") if game else ""
        if game=="relay":
            detail="    Secret Story Relay · "+relay.get("phase","")
        self.status.configure(text="Mic "+io.get("mic","off")+"    Side "+s.get("speaker_side","idle")+"    Camera "+io.get("camera","off")+"    Wheels "+guard.get("reason","stationary")
                              +"    Story "+((relay.get("source") if game=="relay" else s.get("story_source")) or "ready")+detail)
        face=self.preview_face if time.monotonic()<self.preview_until else s.get("face","idle")
        self.draw(face,s.get("phase",""))
        clock=s.get("study_clock")
        if clock:
            elapsed=max(0.0,time.monotonic()-clock["opened"])
            duration=clock["closed"]-clock["opened"]
            self.canvas.create_text(8,6,anchor="nw",fill="#0B3558",font=("Sans",12,"bold"),
                                    text=f"Turn {s.get('round',1)}    {elapsed:.2f} / {duration:.2f} s")

    def draw(self,face,phase):
        c=self.canvas
        c.delete("all")
        w,h=max(c.winfo_width(),200),max(c.winfo_height(),85)
        scale=min(w/410,h/166)
        ox,oy=w/2,h/2
        if phase=="beat":
            oy+=math.sin(time.monotonic()*9)*4*scale
        def coords(*xy):
            return tuple((ox if i%2==0 else oy)+n*scale for i,n in enumerate(xy))
        dark="#063855"
        edge="#0089DB"
        ice="#D5F5FF"
        blue="#00B9F0"
        stroke=max(2,round(3.8*scale))
        # Space for the ears and the local activity indicator at both sides.
        for side in (-1,1):
            c.create_polygon(*coords(side*67,-44,side*117,-82,side*149,-54,
                                     side*127,24,side*98,22),smooth=True,
                             fill="#1374C5",outline=dark,width=stroke)
            c.create_line(*coords(side*106,-41,side*121,-49,side*116,-13),
                          smooth=True,fill="#5AD9FF",width=stroke,capstyle="round")
        c.create_oval(*coords(-106,-73,106,74),fill="#FFFFFF",outline=edge,width=stroke)
        c.create_oval(*coords(-94,-61,94,64),fill=dark,outline=ice,width=stroke)
        blink=int(time.monotonic()*10)%42<2
        for x in (-44,44):
            if blink or face=="happy":
                c.create_arc(*coords(x-14,-21,x+14,9),start=5,extent=170,style="arc",
                             width=6*scale,outline="#56E5FF")
            else:
                ry=18 if face=="curious" else 14
                c.create_oval(*coords(x-11,-10-ry,x+11,-10+ry),fill="#53E4FF",outline="")
                c.create_oval(*coords(x-6,-20,x+1,-13),fill="white",outline="")
            c.create_oval(*coords(x-11,13,x+11,20),fill="#3583AE" if face!="happy" else "#FF93A6",outline="")
        c.create_polygon(*coords(-11,9,11,9,0,23),fill="white",smooth=True)
        if face=="curious":
            c.create_line(*coords(32,-34,56,-41),width=stroke,fill=blue,capstyle="round")
            c.create_oval(*coords(-7,24,7,39),outline=ice,width=stroke)
        else:
            c.create_arc(*coords(-20,9,20,42 if face=="happy" else 35),start=205,extent=130,
                         style="arc",width=stroke,outline=ice)
        if face=="listening":
            for i in range(3):
                high=abs(math.sin(time.monotonic()*6+i))*18+6
                for side in (-1,1):
                    x=side*(150+i*14)
                    c.create_line(*coords(x,-high,x,high),fill=edge,width=stroke,capstyle="round")

def local_panel(devices=False,online=False,data=None):
    import tkinter as tk
    from .runtime import Runtime
    root=tk.Tk()
    app=Runtime(devices=devices,motion=False,online=online,data=data)
    panel=Panel(root,app.act,preview=not devices)
    def refresh():
        app.operator_at=time.monotonic()
        app.tick()
        panel.update(app.state())
        root.after(50,refresh)
    try:
        refresh()
        root.mainloop()
    finally:
        app.close()
