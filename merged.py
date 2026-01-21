from FinalRTM_Backend import load_or_build_dataset, decode_line
import tkinter as tk 
from tkinter import simpledialog
from PIL import Image, ImageTk
import threading
import os
import time

# ================= USER CONFIG =================
Config_file = "REML_1257L&1260F_Config.txt"
logFileTime = 1
delay = logFileTime * 0.1 * 60
firstTime = True
registor = False

# ================= COLORS =================
BG = "#1E2228"
FG = "#EAEAEA"
ON = "#3FC56B"
OFF = "#4B4E57"
FAULT = "#EC4141"
TITLE = "#4FA3FF"
HEADER_BG = "#15181D"
BTN_GREEN = "#23C552"
BTN_RED = "#E03131"

# ================= HELPERS =================
def is_fault(signal):
    return any(k in signal for k in ["Fault", "Over", "Under", "LIN"])

class ScrollableRegion(tk.Frame):
    def __init__(self, parent, title):
        super().__init__(parent, bg=BG, bd=2, relief="ridge")

        tk.Label(self, text=title, bg=BG, fg=TITLE,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=10, pady=5)

        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=BG)

        self.inner.bind("<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.inner.bind("<Enter>", self._bind)
        self.inner.bind("<Leave>", self._unbind)

    def _bind(self, _):
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def _unbind(self, _):
        self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, e):
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

class LIN4GridGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("LIN Switch Monitoring Dashboard")
        self.root.state("zoomed")
        self.root.configure(bg=BG)
        self.base = (simpledialog.askstring("Setup", "Enter Log File Name:", parent=self.root) or "LHCM-03").strip()

        self.wait_start_time = None
        self.conclusion_time = 1 * delay
        
        # ---------- DATA ----------
        self.dataset, self.Customer, self.mod = load_or_build_dataset(Config_file)
        pubs = sorted({f["Publisher"] for f in self.dataset.values()})
        self.mod1, self.mod2 = pubs[:2]

        self.switches = {self.mod1: set(), self.mod2: set()}
        self.faults = {self.mod1: set(), self.mod2: set()}

        for f in self.dataset.values():
            for b in f["Bytes"].values():
                for s in b.values():
                    (self.faults if is_fault(s) else self.switches)[f["Publisher"]].add(s)

        self.indicators = {}
        self.count = {}
        self.signal_state = {}

        # ---------- GLOBAL FAULT COUNTS ----------
        self.global_fault_count = {"LIN": 0, "BUS": 0, "POWER": 0}

        # ---------- STATUS ----------
        self.run_state = "IDLE"
        self.blink_on = True
        self.blink_job = None

        self.stop = False
        self.thread = None

        # ---------- UI ----------
        self.build_header()
        self.build_buttons()
        self.build_grids()

    # ================= HEADER =================
    def build_header(self):
        header = tk.Frame(self.root, bg=HEADER_BG)
        header.pack(fill="x")

        tk.Label(
            header,
            text=f"Customer : {self.Customer} | Switch : {self.mod} | Log : {self.base}",
            fg=TITLE, bg=HEADER_BG,
            font=("Segoe UI", 16, "bold")
        ).pack(side="left", padx=20)

        self.fault_labels = {}
        for f in ["LIN", "BUS", "POWER"]:
            lbl = tk.Label(header, text=f"{f} FAULT: 0",
                           fg=OFF, bg=HEADER_BG,
                           font=("Segoe UI", 14, "bold"))
            lbl.pack(side="left", padx=12)
            self.fault_labels[f] = lbl

        self.status_label = tk.Label(
            header, text="● IDLE", fg="#888888",
            bg=HEADER_BG, font=("Segoe UI", 14, "bold")
        )
        self.status_label.pack(side="left", padx=20)

        try:
            img = Image.open("images-1.jpg").resize((180, 72))
            self.logo = ImageTk.PhotoImage(img)
            tk.Label(header, image=self.logo, bg=HEADER_BG).pack(side="right", padx=20)
        except:
            pass

    # ================= BUTTONS =================
    def build_buttons(self):
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", pady=6)

        tk.Button(bar, text="START", bg=BTN_GREEN, fg="white",
                  font=("Segoe UI", 14, "bold"),
                  width=12, command=self.start).pack(side="left", padx=20)

        tk.Button(bar, text="QUIT", bg=BTN_RED, fg="white",
                  font=("Segoe UI", 14, "bold"),
                  width=12, command=self.quit).pack(side="left")

    # ================= GRIDS =================
    def build_grids(self):
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure((0,1), weight=1)
        body.grid_rowconfigure(0, weight=6)
        body.grid_rowconfigure(1, weight=1)

        self.tl = ScrollableRegion(body, f"{self.mod1} SWITCHES")
        self.tr = ScrollableRegion(body, f"{self.mod2} SWITCHES")
        self.bl = ScrollableRegion(body, f"{self.mod1} FAULTS")
        self.br = ScrollableRegion(body, f"{self.mod2} FAULTS")

        self.tl.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.tr.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
        self.bl.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        self.br.grid(row=1, column=1, sticky="nsew", padx=5, pady=5)

        self.populate(self.tl.inner, self.switches[self.mod1])
        self.populate(self.tr.inner, self.switches[self.mod2])
        self.populate(self.bl.inner, self.faults[self.mod1])
        self.populate(self.br.inner, self.faults[self.mod2])

    def populate(self, parent, signals):
        for s in sorted(signals):
            r = tk.Frame(parent, bg=BG)
            r.pack(fill="x", padx=5, pady=2)

            tk.Label(r, text=s, fg=FG, bg=BG,
                     font=("Segoe UI", 11),
                     width=40, anchor="w").pack(side="left")

            c = tk.Canvas(r, width=16, height=16, bg=BG, highlightthickness=0)
            o = c.create_oval(2,2,14,14, fill=OFF)
            c.pack(side="left", padx=5)

            l = tk.Label(r, text="0", fg=FAULT, bg=BG,
                         font=("Segoe UI", 11, "bold"), width=4)
            l.pack(side="left")

            self.indicators[s] = (c, o, l)
            self.count[s] = 0
            self.signal_state[s] = False 

    # ================= PROCESS =================
    def start(self):
        self.reset()
        self.stop = False
        self.set_status("RUNNING")
        self.thread = threading.Thread(target=self.read_logs, daemon=True)
        self.thread.start()

    def read_logs(self):
        idx = 0
        while not self.stop:
            fname = f"{self.base}_S0_T{idx}.log"
            if os.path.exists(fname):
                self.set_status("RUNNING")
                try:
                    with open(fname) as fd:
                        for line in fd:
                            self.process(line)
                    idx += 1
                except:
                    if self.wait_start_time is None:
                        self.set_status("WAITING")
                    else:
                        elapsed = time.time() - self.wait_start_time
                        if elapsed >= self.conclusion_time:
                            self.set_status("COMPLETED")
                            self.stop = True
                            return

                    time.sleep(delay)
            else:
                # No new file found
                if self.wait_start_time is None:
                    self.set_status("WAITING")

                else:
                    elapsed = time.time() - self.wait_start_time
                    if elapsed >= self.conclusion_time:
                        self.set_status("COMPLETED")
                        self.stop = True
                        return

                time.sleep(2)

    def process(self, line):

        events = decode_line(line, self.dataset)
        global registor,firstTime

        # Extract frame-level info once
        parts = line.split()
        
        if len(parts) < 6:
            return
    
        try:
            frame_id = int(parts[3], 16)
            dlc = int(parts[4])
            payload = [int(b, 16) for b in parts[5:5 + dlc]]
        except:
            return
    
        if frame_id not in self.dataset:
            return
    
        frame = self.dataset[frame_id]
    
        # ---------- GLOBAL FAULTS ----------
        for e in events:
            err = e.get("error")

            # ---- LOG ERROR ----
            if err and err != "SWITCH_ACTIVATED":
                self.log_error_event(e)

            if err == "LIN_FAULT":
                self.increment_global_fault("LIN")
            elif err == "POWER_FAULT":
                self.increment_global_fault("POWER")
            elif err in ("SLAVE_NOT_RESPONDING", "BUS_FAULT"):
                self.increment_global_fault("BUS")

        # ---------- SIGNAL STATE COMPARISON ----------
        for byte_idx, bit_map in frame["Bytes"].items():
            if byte_idx >= len(payload):
                continue
            
            byte_val = payload[byte_idx]
    
            for mask, signal in bit_map.items():
                current_state = bool(byte_val & mask)
                previous_state = self.signal_state.get(signal, False)
    
                # OFF → ON  (COUNT THIS)
                if  previous_state  != current_state:
                    if not firstTime:
                        print(1)
                        self.count[signal] += 1
                        canvas, oval, label = self.indicators[signal]
                        canvas.itemconfig(oval, fill=FAULT)
                        label.config(text=str(self.count[signal]))
                        registor = True
    
                # ON → OFF
                if previous_state == current_state:
                    canvas, oval, _ = self.indicators[signal]
                    canvas.itemconfig(oval, fill=OFF)
    
                # Store state
                self.signal_state[signal] = current_state
                firstTime = False

        fileName = f"{self.Customer}_{self.mod}_error.log"
        try: 
            with open(fileName, 'x') as file:
                file.write("Starting")
        except:
            pass
        
        if not events:
            pass
        else:
            if not firstTime and registor:
                with open(fileName, 'a') as file:
                    file.write(f"Date - {events[0]["date"]} Time - {events[0]["time"]} Signal - {events[0]["signal"]} Error - {events[0]["error"]}")


    
    
    def increment_global_fault(self, ftype):
        self.global_fault_count[ftype] += 1
        self.fault_labels[ftype].config(
            text=f"{ftype} FAULT: {self.global_fault_count[ftype]}",
            fg=FAULT
        )

    # ================= STATUS =================
    def set_status(self, state):
        self.run_state = state

        if state == "IDLE":
            self.status_label.config(text="● IDLE", fg="#888888")
            self.stop_blink()

        elif state == "RUNNING":
            self.status_label.config(text="● RUNNING", fg=FAULT)
            self.wait_start_time = None
            self.start_blink()

        elif state == "WAITING":
            self.status_label.config(text="● WAITING FOR LOG FILE", fg=FAULT)
            if self.wait_start_time is None:
                self.wait_start_time = time.time()
            self.start_blink()

        elif state == "COMPLETED":
            self.status_label.config(text="● COMPLETED", fg=ON)
            self.stop_blink()

        

    def start_blink(self):
        if self.blink_job:
            return
        self.blink_on = True
        self.blink_status()

    def stop_blink(self):
        if self.blink_job:
            self.root.after_cancel(self.blink_job)
            self.blink_job = None

    def blink_status(self):
        if self.run_state == "IDLE":
            return
        self.status_label.config(fg=FAULT if self.blink_on else HEADER_BG)
        self.blink_on = not self.blink_on
        self.blink_job = self.root.after(500, self.blink_status)

    # ================= RESET / QUIT =================
    def reset(self):
        self.wait_start_time = None
        for sig, (c, o, lbl) in self.indicators.items():
            c.itemconfig(o, fill=OFF)
            lbl.config(text="0")
            self.count[sig] = 0
            self.signal_state[sig] = False

        for f in self.global_fault_count:
            self.global_fault_count[f] = 0
            self.fault_labels[f].config(text=f"{f} FAULT: 0", fg=OFF)

    def quit(self):
        self.stop = True
        self.set_status("IDLE")
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = LIN4GridGUI(root)
    root.mainloop()
