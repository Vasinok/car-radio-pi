import os, time, subprocess, tkinter as tk

FLAG = "/tmp/in_yt"
env = {**os.environ, "DISPLAY": ":0"}

while True:
    if os.path.exists(FLAG):
        root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        # 56x34+0+11 — размер кнопки 56×34, позиция левый верхний угол (+0 по X, +11 по Y).
        root.geometry("56x34+0+11")
        cv = tk.Canvas(root, width=56, height=34, bg="#0f0f0f", highlightthickness=0)
        cv.pack()
        r = 12
        pts = [0,0, 56-r,0, 56,0, 56,r, 56,34-r, 56,34, 56-r,34, 0,34, 0,0]
        # #dc2626 — красный цвет кнопки «Вийти».
        cv.create_polygon(pts, smooth=True, fill="#dc2626", outline="")
        # sans-serif, 10, bold — шрифт без засечек, 10 px, жирный. «Вийти» — надпись на кнопке.
        cv.create_text(27, 17, text="Вийти", fill="#fff", font=("sans-serif", 10, "bold"))
        def go_home(e=None):
            if os.path.exists(FLAG): os.remove(FLAG)
            subprocess.Popen(["xdotool", "key", "ctrl+w"], env=env)
            root.destroy()
        cv.bind("<Button-1>", go_home)
        def check():
            if not os.path.exists(FLAG): root.destroy()
            else: root.after(400, check)
        root.after(400, check)
        root.mainloop()
    time.sleep(0.4)
