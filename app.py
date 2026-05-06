import json
import queue
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from tkinter import END, BOTH, LEFT, RIGHT, X, Y, VERTICAL, filedialog, messagebox, scrolledtext
import tkinter as tk
from tkinter import ttk

from pynput import keyboard, mouse


@dataclass
class MacroEvent:
    delay: float
    kind: str
    action: str
    data: dict


GLOBAL_HOTKEYS = {keyboard.Key.f6, keyboard.Key.f7, keyboard.Key.f8}


def format_event_summary(event):
    if event.kind == "mouse" and event.action == "move":
        return f"move -> ({event.data.get('x')}, {event.data.get('y')})"
    if event.kind == "mouse" and event.action == "click":
        state = "down" if event.data.get("pressed") else "up"
        return f"click {event.data.get('button')} {state} @ ({event.data.get('x')}, {event.data.get('y')})"
    if event.kind == "mouse" and event.action == "scroll":
        return f"scroll ({event.data.get('dx')}, {event.data.get('dy')}) @ ({event.data.get('x')}, {event.data.get('y')})"
    if event.kind == "keyboard":
        key_data = event.data.get("key", {})
        key_name = key_data.get("char") or key_data.get("name") or key_data.get("vk")
        return f"{event.action} {key_name}"
    return json.dumps(event.data, ensure_ascii=True)


def serialize_key(key_obj):
    if isinstance(key_obj, keyboard.KeyCode):
        return {
            "type": "keycode",
            "char": key_obj.char,
            "vk": key_obj.vk,
        }
    return {
        "type": "key",
        "name": getattr(key_obj, "name", str(key_obj).replace("Key.", "")),
    }


def deserialize_key(data):
    if data["type"] == "keycode":
        if data.get("char") is not None:
            return keyboard.KeyCode.from_char(data["char"])
        return keyboard.KeyCode.from_vk(data["vk"])
    return getattr(keyboard.Key, data["name"])


def serialize_button(button_obj):
    return button_obj.name


def deserialize_button(name):
    return getattr(mouse.Button, name)


class MacroRecorder:
    def __init__(self, event_queue):
        self.event_queue = event_queue
        self.events = []
        self.recording = False
        self._last_timestamp = None
        self._mouse_listener = None
        self._keyboard_listener = None
        self._last_move = 0.0
        self._last_position = None

    def start(self):
        if self.recording:
            return

        self.events = []
        self.recording = True
        self._last_timestamp = time.perf_counter()
        self._last_move = 0.0
        self._last_position = None

        self._mouse_listener = mouse.Listener(
            on_move=self._on_move,
            on_click=self._on_click,
            on_scroll=self._on_scroll,
        )
        self._keyboard_listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
        )
        self._mouse_listener.start()
        self._keyboard_listener.start()
        self.event_queue.put(("status", "Dang ghi thao tac..."))

    def stop(self):
        if not self.recording:
            return

        self.recording = False
        if self._mouse_listener is not None:
            self._mouse_listener.stop()
            self._mouse_listener = None
        if self._keyboard_listener is not None:
            self._keyboard_listener.stop()
            self._keyboard_listener = None
        self.event_queue.put(("status", f"Da dung ghi. Tong su kien: {len(self.events)}"))

    def _next_delay(self):
        now = time.perf_counter()
        delay = now - self._last_timestamp
        self._last_timestamp = now
        return round(delay, 4)

    def _push_event(self, kind, action, data):
        event = MacroEvent(
            delay=self._next_delay(),
            kind=kind,
            action=action,
            data=data,
        )
        self.events.append(event)
        self.event_queue.put(("event_count", len(self.events)))

    def _on_move(self, x, y):
        if not self.recording:
            return

        now = time.perf_counter()
        position = (x, y)
        if self._last_position == position:
            return
        if now - self._last_move < 0.05:
            return

        self._last_move = now
        self._last_position = position
        self._push_event("mouse", "move", {"x": x, "y": y})

    def _on_click(self, x, y, button_obj, pressed):
        if not self.recording:
            return
        self._push_event(
            "mouse",
            "click",
            {
                "x": x,
                "y": y,
                "button": serialize_button(button_obj),
                "pressed": pressed,
            },
        )

    def _on_scroll(self, x, y, dx, dy):
        if not self.recording:
            return
        self._push_event(
            "mouse",
            "scroll",
            {"x": x, "y": y, "dx": dx, "dy": dy},
        )

    def _on_press(self, key_obj):
        if not self.recording:
            return
        if key_obj in GLOBAL_HOTKEYS:
            return
        self._push_event("keyboard", "press", {"key": serialize_key(key_obj)})

    def _on_release(self, key_obj):
        if not self.recording:
            return
        if key_obj in GLOBAL_HOTKEYS:
            return
        self._push_event("keyboard", "release", {"key": serialize_key(key_obj)})


class MacroPlayer:
    def __init__(self, event_queue):
        self.event_queue = event_queue
        self.mouse_controller = mouse.Controller()
        self.keyboard_controller = keyboard.Controller()
        self.stop_requested = threading.Event()
        self.playing = False

    def request_stop(self):
        self.stop_requested.set()

    def play_async(self, events, loop_count, start_delay):
        if self.playing:
            return False

        self.playing = True
        self.stop_requested.clear()
        worker = threading.Thread(
            target=self._play,
            args=(events, loop_count, start_delay),
            daemon=True,
        )
        worker.start()
        return True

    def _sleep_or_stop(self, seconds):
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            if self.stop_requested.is_set():
                return False
            time.sleep(0.01)
        return True

    def _play(self, events, loop_count, start_delay):
        stop_listener = keyboard.Listener(on_press=self._on_stop_hotkey)
        stop_listener.start()
        try:
            self.event_queue.put(("status", "San sang phat lai. Nhan F8 de dung."))
            if start_delay > 0 and not self._sleep_or_stop(start_delay):
                return

            total_loops = loop_count if loop_count > 0 else 1
            for index in range(total_loops):
                self.event_queue.put(("status", f"Dang phat vong {index + 1}/{total_loops}"))
                for item in events:
                    if self.stop_requested.is_set():
                        return
                    if item.delay > 0 and not self._sleep_or_stop(item.delay):
                        return
                    self._dispatch(item)
            self.event_queue.put(("status", "Phat lai hoan tat."))
        finally:
            stop_listener.stop()
            self.playing = False
            self.stop_requested.clear()
            self.event_queue.put(("playback_finished", None))

    def _on_stop_hotkey(self, key_obj):
        if key_obj == keyboard.Key.f8:
            self.request_stop()
            return False
        return True

    def _dispatch(self, item):
        if item.kind == "mouse":
            self._dispatch_mouse(item)
            return
        self._dispatch_keyboard(item)

    def _dispatch_mouse(self, item):
        if item.action == "move":
            self.mouse_controller.position = (item.data["x"], item.data["y"])
            return

        if item.action == "click":
            self.mouse_controller.position = (item.data["x"], item.data["y"])
            button_obj = deserialize_button(item.data["button"])
            if item.data["pressed"]:
                self.mouse_controller.press(button_obj)
            else:
                self.mouse_controller.release(button_obj)
            return

        if item.action == "scroll":
            self.mouse_controller.position = (item.data["x"], item.data["y"])
            self.mouse_controller.scroll(item.data["dx"], item.data["dy"])

    def _dispatch_keyboard(self, item):
        key_obj = deserialize_key(item.data["key"])
        if item.action == "press":
            self.keyboard_controller.press(key_obj)
        else:
            self.keyboard_controller.release(key_obj)


class MacroApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Auto Click + Keyboard Macro")
        self.root.geometry("760x560")

        self.event_queue = queue.Queue()
        self.recorder = MacroRecorder(self.event_queue)
        self.player = MacroPlayer(self.event_queue)
        self.events = []
        self._record_arm_token = 0
        self._record_arm_active = False
        self._hotkey_listener = None
        self._selected_event_index = None

        self.arm_delay_var = tk.DoubleVar(value=3.0)
        self.play_delay_var = tk.DoubleVar(value=3.0)
        self.loop_count_var = tk.IntVar(value=1)
        self.status_var = tk.StringVar(value="San sang")
        self.event_count_var = tk.StringVar(value="0 su kien")
        self.selected_step_var = tk.StringVar(value="Chua chon buoc")
        self.edit_delay_var = tk.StringVar(value="0.0")
        self.edit_kind_var = tk.StringVar(value="mouse")
        self.edit_action_var = tk.StringVar(value="move")

        self._build_ui()
        self._start_hotkeys()
        self.root.after(100, self._drain_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        frame = ttk.Frame(self.root, padding=16)
        frame.pack(fill=BOTH, expand=True)

        title = ttk.Label(frame, text="Macro chuot va ban phim", font=("Segoe UI", 18, "bold"))
        title.pack(anchor="w")

        subtitle = ttk.Label(
            frame,
            text="Ghi lai thao tac, luu thanh file JSON, sua tung buoc ngay trong app, va phat lai khi can. F6 ghi, F7 phat, F8 dung.",
            wraplength=700,
        )
        subtitle.pack(anchor="w", pady=(6, 14))

        controls = ttk.LabelFrame(frame, text="Dieu khien", padding=12)
        controls.pack(fill="x")

        button_row = ttk.Frame(controls)
        button_row.pack(fill="x")

        self.record_button = ttk.Button(button_row, text="Bat dau ghi", command=self.arm_recording)
        self.record_button.pack(side=LEFT)

        self.stop_record_button = ttk.Button(button_row, text="Dung ghi", command=self.stop_recording)
        self.stop_record_button.pack(side=LEFT, padx=(8, 0))

        self.play_button = ttk.Button(button_row, text="Phat lai", command=self.play_macro)
        self.play_button.pack(side=LEFT, padx=(8, 0))

        self.stop_play_button = ttk.Button(button_row, text="Dung playback", command=self.stop_playback)
        self.stop_play_button.pack(side=LEFT, padx=(8, 0))

        self.clear_button = ttk.Button(button_row, text="Xoa macro", command=self.clear_events)
        self.clear_button.pack(side=LEFT, padx=(8, 0))

        grid = ttk.Frame(controls)
        grid.pack(fill="x", pady=(12, 0))

        ttk.Label(grid, text="Tre truoc khi ghi (giay)").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(grid, from_=0, to=10, increment=0.5, textvariable=self.arm_delay_var, width=8).grid(row=0, column=1, padx=(8, 18), sticky="w")

        ttk.Label(grid, text="Tre truoc khi phat (giay)").grid(row=0, column=2, sticky="w")
        ttk.Spinbox(grid, from_=0, to=10, increment=0.5, textvariable=self.play_delay_var, width=8).grid(row=0, column=3, padx=(8, 18), sticky="w")

        ttk.Label(grid, text="So lan lap").grid(row=0, column=4, sticky="w")
        ttk.Spinbox(grid, from_=1, to=999, textvariable=self.loop_count_var, width=8).grid(row=0, column=5, padx=(8, 0), sticky="w")

        file_actions = ttk.Frame(frame)
        file_actions.pack(fill="x", pady=(14, 10))

        ttk.Button(file_actions, text="Luu JSON", command=self.save_events).pack(side=LEFT)
        ttk.Button(file_actions, text="Mo JSON", command=self.load_events).pack(side=LEFT, padx=(8, 0))
        ttk.Label(file_actions, textvariable=self.event_count_var).pack(side=RIGHT)

        editor_frame = ttk.Panedwindow(frame, orient="horizontal")
        editor_frame.pack(fill=BOTH, expand=True, pady=(0, 10))

        step_list_frame = ttk.LabelFrame(editor_frame, text="Cac buoc macro", padding=8)
        editor_frame.add(step_list_frame, weight=3)

        columns = ("step", "delay", "kind", "action", "summary")
        self.event_tree = ttk.Treeview(step_list_frame, columns=columns, show="headings", height=12)
        self.event_tree.heading("step", text="#")
        self.event_tree.heading("delay", text="Delay")
        self.event_tree.heading("kind", text="Loai")
        self.event_tree.heading("action", text="Action")
        self.event_tree.heading("summary", text="Chi tiet")
        self.event_tree.column("step", width=44, anchor="center")
        self.event_tree.column("delay", width=70, anchor="center")
        self.event_tree.column("kind", width=80, anchor="center")
        self.event_tree.column("action", width=80, anchor="center")
        self.event_tree.column("summary", width=320, anchor="w")
        self.event_tree.pack(side=LEFT, fill=BOTH, expand=True)
        self.event_tree.bind("<<TreeviewSelect>>", self._on_event_selected)

        tree_scroll = ttk.Scrollbar(step_list_frame, orient=VERTICAL, command=self.event_tree.yview)
        tree_scroll.pack(side=RIGHT, fill=Y)
        self.event_tree.configure(yscrollcommand=tree_scroll.set)

        editor_detail = ttk.LabelFrame(editor_frame, text="Sua buoc da chon", padding=10)
        editor_frame.add(editor_detail, weight=2)

        ttk.Label(editor_detail, textvariable=self.selected_step_var, font=("Segoe UI", 10, "bold")).pack(anchor="w")

        form = ttk.Frame(editor_detail)
        form.pack(fill=X, pady=(10, 0))

        ttk.Label(form, text="Delay").grid(row=0, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.edit_delay_var, width=12).grid(row=0, column=1, sticky="we", padx=(8, 0))

        ttk.Label(form, text="Loai").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Combobox(form, textvariable=self.edit_kind_var, values=("mouse", "keyboard"), state="readonly", width=10).grid(row=1, column=1, sticky="we", padx=(8, 0), pady=(8, 0))

        ttk.Label(form, text="Action").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(form, textvariable=self.edit_action_var, width=16).grid(row=2, column=1, sticky="we", padx=(8, 0), pady=(8, 0))
        form.columnconfigure(1, weight=1)

        ttk.Label(editor_detail, text="Data JSON").pack(anchor="w", pady=(10, 4))
        self.data_editor = scrolledtext.ScrolledText(editor_detail, wrap="word", height=10)
        self.data_editor.pack(fill=BOTH, expand=True)

        action_row = ttk.Frame(editor_detail)
        action_row.pack(fill=X, pady=(10, 0))

        ttk.Button(action_row, text="Ap dung", command=self.apply_event_edit).pack(side=LEFT)
        ttk.Button(action_row, text="Nhan ban", command=self.duplicate_selected_event).pack(side=LEFT, padx=(8, 0))
        ttk.Button(action_row, text="Xoa", command=self.delete_selected_event).pack(side=LEFT, padx=(8, 0))
        ttk.Button(action_row, text="Len", command=lambda: self.move_selected_event(-1)).pack(side=LEFT, padx=(8, 0))
        ttk.Button(action_row, text="Xuong", command=lambda: self.move_selected_event(1)).pack(side=LEFT, padx=(8, 0))

        log_frame = ttk.LabelFrame(frame, text="Trang thai", padding=8)
        log_frame.pack(fill=BOTH, expand=True)

        self.log_box = scrolledtext.ScrolledText(log_frame, wrap="word", height=18)
        self.log_box.pack(fill=BOTH, expand=True)
        self.log_box.insert(END, "App da san sang.\n")
        self.log_box.configure(state="disabled")

        status_bar = ttk.Label(frame, textvariable=self.status_var, anchor="w")
        status_bar.pack(fill="x", pady=(8, 0))

        self._set_buttons(recording=False, playing=False)
        self._refresh_event_list()

    def _start_hotkeys(self):
        self._hotkey_listener = keyboard.GlobalHotKeys(
            {
                "<f6>": lambda: self.event_queue.put(("hotkey", "record")),
                "<f7>": lambda: self.event_queue.put(("hotkey", "play")),
                "<f8>": lambda: self.event_queue.put(("hotkey", "stop")),
            }
        )
        self._hotkey_listener.start()

    def _log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert(END, f"{time.strftime('%H:%M:%S')} - {message}\n")
        self.log_box.see(END)
        self.log_box.configure(state="disabled")

    def _set_buttons(self, recording, playing):
        self.record_button.configure(state="disabled" if recording or playing else "normal")
        self.stop_record_button.configure(state="normal" if recording else "disabled")
        self.play_button.configure(state="disabled" if recording or playing else "normal")
        self.stop_play_button.configure(state="normal" if playing else "disabled")
        self.clear_button.configure(state="disabled" if recording or playing else "normal")

    def _refresh_event_list(self):
        current_selection = self._selected_event_index
        self.event_tree.delete(*self.event_tree.get_children())
        for index, event in enumerate(self.events):
            self.event_tree.insert(
                "",
                END,
                iid=str(index),
                values=(
                    index + 1,
                    f"{event.delay:.4f}",
                    event.kind,
                    event.action,
                    format_event_summary(event),
                ),
            )

        self.event_count_var.set(f"{len(self.events)} su kien")
        if not self.events:
            self._selected_event_index = None
            self.selected_step_var.set("Chua chon buoc")
            self.edit_delay_var.set("0.0")
            self.edit_kind_var.set("mouse")
            self.edit_action_var.set("move")
            self.data_editor.delete("1.0", END)
            return

        if current_selection is None or current_selection >= len(self.events):
            current_selection = 0
        self._select_event(current_selection)

    def _select_event(self, index):
        if not self.events:
            return
        self._selected_event_index = index
        iid = str(index)
        self.event_tree.selection_set(iid)
        self.event_tree.focus(iid)
        self.event_tree.see(iid)
        self._load_event_into_editor(index)

    def _load_event_into_editor(self, index):
        event = self.events[index]
        self.selected_step_var.set(f"Dang sua buoc {index + 1}/{len(self.events)}")
        self.edit_delay_var.set(f"{event.delay:.4f}")
        self.edit_kind_var.set(event.kind)
        self.edit_action_var.set(event.action)
        self.data_editor.delete("1.0", END)
        self.data_editor.insert("1.0", json.dumps(event.data, indent=2, ensure_ascii=True))

    def _on_event_selected(self, _event):
        selection = self.event_tree.selection()
        if not selection:
            return
        self._selected_event_index = int(selection[0])
        self._load_event_into_editor(self._selected_event_index)

    def arm_recording(self):
        if self.player.playing or self.recorder.recording:
            return

        delay = max(0.0, float(self.arm_delay_var.get()))
        self._record_arm_token += 1
        self._record_arm_active = True
        arm_token = self._record_arm_token
        self._set_buttons(recording=True, playing=False)
        self.status_var.set(f"Se bat dau ghi sau {delay:.1f} giay")
        self._log(f"Da arm che do ghi, bat dau sau {delay:.1f} giay")
        worker = threading.Thread(target=self._delayed_record, args=(delay, arm_token), daemon=True)
        worker.start()

    def _delayed_record(self, delay, arm_token):
        if delay > 0:
            time.sleep(delay)
        if arm_token != self._record_arm_token:
            return
        self._record_arm_active = False
        if not self.player.playing:
            self.recorder.start()

    def stop_recording(self):
        self._record_arm_token += 1
        self._record_arm_active = False
        self.recorder.stop()
        self.events = list(self.recorder.events)
        self._refresh_event_list()
        self._set_buttons(recording=False, playing=False)

    def play_macro(self):
        if not self.events:
            messagebox.showwarning("Chua co macro", "Ban can ghi hoac mo macro truoc khi phat lai.")
            return

        started = self.player.play_async(
            events=list(self.events),
            loop_count=max(1, int(self.loop_count_var.get())),
            start_delay=max(0.0, float(self.play_delay_var.get())),
        )
        if started:
            self._set_buttons(recording=False, playing=True)
            self.status_var.set("Dang playback")

    def stop_playback(self):
        self.player.request_stop()
        self.status_var.set("Dang yeu cau dung playback...")

    def clear_events(self):
        self.events = []
        self.recorder.events = []
        self._refresh_event_list()
        self._log("Da xoa toan bo macro trong bo nho")

    def apply_event_edit(self):
        if self._selected_event_index is None:
            messagebox.showwarning("Chua chon buoc", "Ban can chon mot buoc de sua.")
            return

        try:
            delay = max(0.0, float(self.edit_delay_var.get()))
        except ValueError:
            messagebox.showerror("Delay khong hop le", "Delay phai la so >= 0.")
            return

        try:
            data = json.loads(self.data_editor.get("1.0", END).strip() or "{}")
        except json.JSONDecodeError as exc:
            messagebox.showerror("JSON khong hop le", f"Khong doc duoc data JSON: {exc}")
            return

        if not isinstance(data, dict):
            messagebox.showerror("Data khong hop le", "Data JSON phai la object.")
            return

        self.events[self._selected_event_index] = MacroEvent(
            delay=delay,
            kind=self.edit_kind_var.get().strip() or "mouse",
            action=self.edit_action_var.get().strip() or "move",
            data=data,
        )
        self.recorder.events = list(self.events)
        self._refresh_event_list()
        self._log(f"Da cap nhat buoc {self._selected_event_index + 1}")

    def delete_selected_event(self):
        if self._selected_event_index is None:
            return
        removed_index = self._selected_event_index
        del self.events[removed_index]
        self.recorder.events = list(self.events)
        self._refresh_event_list()
        self._log(f"Da xoa buoc {removed_index + 1}")

    def duplicate_selected_event(self):
        if self._selected_event_index is None:
            return
        source = self.events[self._selected_event_index]
        clone = MacroEvent(source.delay, source.kind, source.action, dict(source.data))
        insert_at = self._selected_event_index + 1
        self.events.insert(insert_at, clone)
        self.recorder.events = list(self.events)
        self._refresh_event_list()
        self._select_event(insert_at)
        self._log(f"Da nhan ban buoc {self._selected_event_index + 1}")

    def move_selected_event(self, direction):
        if self._selected_event_index is None:
            return
        new_index = self._selected_event_index + direction
        if new_index < 0 or new_index >= len(self.events):
            return
        self.events[self._selected_event_index], self.events[new_index] = self.events[new_index], self.events[self._selected_event_index]
        self.recorder.events = list(self.events)
        self._selected_event_index = new_index
        self._refresh_event_list()
        self._select_event(new_index)
        self._log(f"Da doi vi tri buoc sang hang {new_index + 1}")

    def save_events(self):
        if not self.events:
            messagebox.showwarning("Chua co macro", "Khong co su kien nao de luu.")
            return

        file_path = filedialog.asksaveasfilename(
            title="Luu macro JSON",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile="macro.json",
        )
        if not file_path:
            return

        payload = {
            "version": 1,
            "events": [asdict(item) for item in self.events],
        }
        Path(file_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self._log(f"Da luu macro vao {file_path}")

    def load_events(self):
        file_path = filedialog.askopenfilename(
            title="Mo macro JSON",
            filetypes=[("JSON files", "*.json")],
        )
        if not file_path:
            return

        data = json.loads(Path(file_path).read_text(encoding="utf-8"))
        loaded_events = []
        for item in data.get("events", []):
            loaded_events.append(MacroEvent(**item))

        self.events = loaded_events
        self.recorder.events = list(loaded_events)
        self._refresh_event_list()
        self._log(f"Da nap {len(self.events)} su kien tu {file_path}")

    def _handle_hotkey(self, action):
        if action == "record":
            if self.recorder.recording:
                self.stop_recording()
            else:
                self.arm_recording()
            return
        if action == "play":
            if not self.recorder.recording and not self.player.playing:
                self.play_macro()
            return
        if action == "stop":
            if self._record_arm_active:
                self._record_arm_token += 1
                self._record_arm_active = False
                self._set_buttons(recording=False, playing=False)
                self.status_var.set("Da huy lenh cho ghi")
                self._log("Da huy lenh cho ghi")
            if self.recorder.recording:
                self.stop_recording()
                return
            if self.player.playing:
                self.stop_playback()

    def _drain_queue(self):
        while True:
            try:
                event_type, payload = self.event_queue.get_nowait()
            except queue.Empty:
                break

            if event_type == "status":
                self.status_var.set(payload)
                self._log(payload)
            elif event_type == "event_count":
                self.event_count_var.set(f"{payload} su kien")
            elif event_type == "hotkey":
                self._handle_hotkey(payload)
            elif event_type == "playback_finished":
                self._set_buttons(recording=False, playing=False)

        self.root.after(100, self._drain_queue)

    def _on_close(self):
        self._record_arm_token += 1
        self._record_arm_active = False
        self.player.request_stop()
        self.recorder.stop()
        if self._hotkey_listener is not None:
            self._hotkey_listener.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    app = MacroApp(root)
    root.minsize(980, 720)
    root.mainloop()


if __name__ == "__main__":
    main()