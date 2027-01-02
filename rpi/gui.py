#!/usr/bin/env python3
"""7인치 터치 화면(800x480)용 시험 화면. --fullscreen이면 화면 전체를 쓴다."""
import queue
import sys
import threading
import time
import tkinter as tk

import host
from phone import discover
from runner import Runner
from tests import TESTS

BG, CARD, FG, DIM = "#15181d", "#252a32", "#f2f4f7", "#9aa4b2"
BLUE, GREEN, RED, AMBER = "#2f6fed", "#2fa36b", "#d64545", "#c98a1b"
ROUNDS = (1, 10, 50, 100)


class App(tk.Tk):
    def __init__(self, fullscreen=False):
        super().__init__()
        self.title("USB 기능 시험")
        self.configure(bg=BG)
        self.option_add("*Font", ("NanumGothic", -20))
        if fullscreen:
            # 창 관리자가 없는 Lite에서는 크기를 직접 맞춰야 한다
            self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
            self.attributes("-fullscreen", True)
        else:
            self.geometry("800x480")
        self.q = queue.Queue()
        self.phones, self.serial, self.phone_key = [], None, None
        self.enabled = dict.fromkeys(TESTS, True)
        self.rounds, self.runner, self.screen = 10, None, None
        self.show_setup()
        threading.Thread(target=self.scan, daemon=True).start()
        self.after(100, self.poll)

    # --- 공통 ---
    def clear(self, screen):
        for w in self.winfo_children():
            w.destroy()
        self.screen = screen

    def button(self, parent, text, cmd, color=CARD, **kw):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg=FG, activebackground=color,
                         activeforeground=FG, relief="flat", bd=0, highlightthickness=0, **kw)

    def label(self, parent, text="", color=FG, size=20, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                        font=("NanumGothic", -size), **kw)

    def scan(self):
        """준비 화면일 때만 폰을 찾는다."""
        while True:
            if self.screen == "setup":
                phones, notes = discover()
                self.q.put(("phones", ([(p, bool(host.find(p.serial))) for p in phones], notes)))
            time.sleep(3)

    def poll(self):
        while True:
            try:
                kind, data = self.q.get_nowait()
            except queue.Empty:
                break
            if kind == "phones" and self.screen == "setup":
                self.phones, self.notes = data
                self.draw_phones()
            elif kind == "done":
                self.show_result()
            elif self.screen == "run" and kind in ("info", "start", "result"):
                getattr(self, "on_" + kind)(data)
        self.after(100, self.poll)

    # --- 준비 ---
    def show_setup(self):
        self.clear("setup")
        self.phone_key = None
        self.phone_box = tk.Frame(self, bg=BG, height=92)
        self.phone_box.pack(fill="x", padx=12, pady=(10, 4))
        self.phone_box.pack_propagate(False)
        self.label(self.phone_box, "폰을 찾는 중...", DIM).pack(expand=True)

        grid = tk.Frame(self, bg=BG)
        grid.pack(fill="both", expand=True, padx=8)
        for i, (key, (title, _)) in enumerate(TESTS.items()):
            b = self.button(grid, title, None)
            b.configure(command=lambda k=key, b=b: self.toggle(k, b))
            b.grid(row=i // 4, column=i % 4, sticky="nsew", padx=4, pady=4)
            self.paint(b, self.enabled[key])
        for c in range(4):
            grid.columnconfigure(c, weight=1, uniform="a")
        for r in range((len(TESTS) + 3) // 4):
            grid.rowconfigure(r, weight=1, uniform="a")

        bar = tk.Frame(self, bg=BG, height=84)
        bar.pack(fill="x", padx=8, pady=(4, 10))
        bar.pack_propagate(False)
        self.round_btns = {}
        for n in ROUNDS:
            b = self.button(bar, f"{n}회", lambda n=n: self.set_rounds(n), width=5)
            b.pack(side="left", fill="y", padx=4)
            self.round_btns[n] = b
        self.start_btn = self.button(bar, "시작", self.start, GREEN, state="disabled")
        self.start_btn.pack(side="left", fill="both", expand=True, padx=4)
        self.set_rounds(self.rounds)

    def paint(self, b, on):
        b.configure(bg=BLUE if on else CARD, activebackground=BLUE if on else CARD)

    def toggle(self, key, b):
        self.enabled[key] = not self.enabled[key]
        self.paint(b, self.enabled[key])
        self.update_start()

    def set_rounds(self, n):
        self.rounds = n
        for k, b in self.round_btns.items():
            self.paint(b, k == n)

    def selected(self):
        return next((p for p, usb in self.phones if p.serial == self.serial and usb), None)

    def update_start(self):
        ready = self.selected() and any(self.enabled.values())
        self.start_btn.configure(state="normal" if ready else "disabled")

    def draw_phones(self):
        plugged = [p.serial for p, usb in self.phones if usb]
        if self.serial not in plugged:
            self.serial = plugged[0] if plugged else None
        key = ([(p.serial, usb, p.usb, p.wifi) for p, usb in self.phones], self.notes, self.serial)
        if key != self.phone_key:  # 바뀐 것이 없으면 다시 그리지 않아 터치를 방해하지 않는다
            self.phone_key = key
            for w in self.phone_box.winfo_children():
                w.destroy()
            if not self.phones:
                self.label(self.phone_box, self.notes[0] if self.notes else
                           "USB 디버깅을 켠 폰을 연결하세요", AMBER).pack(expand=True)
            for p, usb in self.phones:
                text = (f"{p.model}\nUSB {'연결' if usb else '없음'} · "
                        f"무선 adb {'연결' if p.wifi else '시작할 때 연결'}")
                b = self.button(self.phone_box, text, lambda s=p.serial: self.choose(s),
                                state="normal" if usb else "disabled")
                b.pack(side="left", fill="both", expand=True, padx=4)
                self.paint(b, p.serial == self.serial)
        self.update_start()

    def choose(self, serial):
        self.serial = serial
        self.draw_phones()

    # --- 진행 ---
    def start(self):
        phone = self.selected()
        names = [k for k, on in self.enabled.items() if on]
        if not phone or not names:
            return
        self.clear("run")
        self.counts = {k: [0, 0, 0] for k in names}
        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 4))
        self.now = self.label(top, "준비 중", size=28, anchor="w")
        self.now.pack(side="left")
        self.power = self.label(top, "", RED)
        self.power.pack(side="right")

        grid = tk.Frame(self, bg=BG)
        grid.pack(fill="x", padx=8)
        self.cells = {}
        for i, k in enumerate(names):
            c = self.label(grid, TESTS[k][0] + "\n-", size=18, height=2)
            c.configure(bg=CARD)
            c.grid(row=i // 5, column=i % 5, sticky="nsew", padx=4, pady=4)
            self.cells[k] = c
        for c in range(5):
            grid.columnconfigure(c, weight=1, uniform="a")

        # 중단 버튼을 먼저 배치해 기록이 길어도 가려지지 않게 한다
        self.stop_btn = self.button(self, "중단", self.stop, RED, height=2)
        self.stop_btn.pack(side="bottom", fill="x", padx=12, pady=10)
        self.log = tk.Text(self, bg=CARD, fg=FG, relief="flat", font=("NanumGothic", -15),
                           state="disabled", highlightthickness=0, wrap="word", height=1)
        self.log.pack(fill="both", expand=True, padx=12, pady=(6, 0))
        for name, color in (("FAIL", "#ff8a8a"), ("SKIP", DIM), ("info", "#8fb4ff")):
            self.log.tag_configure(name, foreground=color)

        self.runner = Runner(phone, names, self.rounds, lambda k, d: self.q.put((k, d)))
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        try:
            self.runner.run()
        except Exception as e:  # 예상하지 못한 오류로 화면이 멈춰 있지 않게 한다
            self.runner.aborted = f"{type(e).__name__}: {e}"
            raise
        finally:
            self.q.put(("done", None))

    def stop(self):
        self.runner.stop.set()
        self.stop_btn.configure(text="중단하는 중...", state="disabled")

    def write(self, text, tag=""):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        if int(self.log.index("end-1c").split(".")[0]) > 300:
            self.log.delete("1.0", "100.0")
        self.log.configure(state="disabled")
        self.log.see("end")

    def on_info(self, text):
        self.write(text, "info")

    def on_start(self, data):
        n, name = data
        self.now.configure(text=f"{n}/{self.rounds}회  {TESTS[name][0]}")
        for k, c in self.cells.items():
            c.configure(highlightthickness=2, highlightbackground=BLUE if k == name else BG)

    def on_result(self, r):
        c = self.counts[r["test"]]
        c[("PASS", "FAIL", "SKIP").index(r["result"])] += 1
        p, f, s = c
        text = "건너뜀" if s and not p + f else f"성공 {p}  실패 {f}"
        self.cells[r["test"]].configure(text=f"{TESTS[r['test']][0]}\n{text}",
                                        bg=RED if f else GREEN if p else CARD)
        if r["undervolt"] in ("now", "past"):
            self.power.configure(text="저전압 감지")
        self.write(f"{r['round']}회 {TESTS[r['test']][0]} {r['result']} {r['total_s']}s "
                   f"{r['detail']}", r["result"])

    # --- 결과 ---
    def show_result(self):
        r = self.runner
        self.clear("result")
        title = r.aborted or ("모두 통과" if r.ok else "실패 있음")
        self.label(self, title, GREEN if r.ok else "#ff8a8a", 28 if len(title) < 30 else 18,
                   anchor="w", wraplength=770, justify="left").pack(fill="x", padx=14, pady=(10, 2))
        bar = tk.Frame(self, bg=BG, height=66)
        bar.pack(side="bottom", fill="x", padx=8, pady=8)
        bar.pack_propagate(False)
        self.button(bar, "처음으로", self.show_setup).pack(
            side="left", fill="both", expand=True, padx=4)
        self.button(bar, "다시 실행", self.rerun, BLUE).pack(
            side="left", fill="both", expand=True, padx=4)
        if r.path:
            self.label(self, f"results/{r.path.name}", DIM, 14, anchor="w").pack(
                side="bottom", fill="x", padx=14)
        t = tk.Frame(self, bg=BG)
        t.pack(fill="both", expand=True, padx=10)
        sec = lambda v: "-" if v is None else f"{v:.2f}s"
        rows = [("항목", "성공", "인식", "전체", "마지막 문제")]
        for s in r.summary():
            done = s["pass"] + s["fail"]
            rows.append((TESTS[s["test"]][0], f"{s['pass']}/{done}" if done else "건너뜀",
                         sec(s["enum_s"]), sec(s["total_s"]), s["last_problem"][:60]))
        for y, row in enumerate(rows):
            bad = y and row[1] != "건너뜀" and len(set(row[1].split("/"))) > 1
            for x, v in enumerate(row):
                color = DIM if not y else "#ff8a8a" if bad else FG
                self.label(t, v, color, 14, anchor="w").grid(row=y, column=x, sticky="w",
                                                             padx=6)
        t.columnconfigure(4, weight=1)

    def rerun(self):
        # 무선 adb 이름이 새로 생겼을 수 있지만 connect()가 다시 확인한다
        self.start() if self.selected() else self.show_setup()


if __name__ == "__main__":
    App("--fullscreen" in sys.argv[1:]).mainloop()
