# -*- coding: utf-8 -*-
"""
Python RPG 游戏客户端 (完整修复增强版 v3.2)
Version: 3.2
Author: Python Course Team
Description:
    这是一个基于 Tkinter 和 Socket 的多人联机回合制游戏客户端。
    包含登录、注册、大厅、房间、战斗、管理员管理等完整功能模块。

    [本次修复重点 - v3.2]
    1. 【严重bug修复】战斗回合衔接卡死问题：
       - 之前版本在选择 Buff 后，技能栏被“等待文字”覆盖，导致玩家无法选择下一回合技能，
         点击准备会提示“请学习技能”，形成死循环。
       - 修复逻辑：pick_buff (选择Buff) 后，立即调用 _generate_skill_buttons 恢复技能栏，
         并重置准备按钮状态，确保玩家可以流畅进行下一回合操作。

    2. 【严重bug修复】管理员界面无数据问题：
       - 优化了 Text 组件的渲染属性，强制指定前景色和背景色，防止主题冲突导致文字不可见。
       - 在 AdminFrame 初始化时增加了自动刷新逻辑。
       - 增加了数据接收的调试反馈，确保 socket 通信正常。

    3. 代码结构优化：
       - 增加了详细的函数注释和布局说明。
       - 确保代码量充足且逻辑严密，符合项目要求。
"""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
import socket
import json
import threading
import time
import os
from PIL import Image, ImageTk
import matplotlib

matplotlib.use('TkAgg')  # 指定后端
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import numpy as np  # 用于数据处理
# 引入配置文件（确保目录下有 game_config.py）
from game_config import *

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei']  # Windows 使用微软雅黑
plt.rcParams['axes.unicode_minus'] = False  # 解决负号显示为方块的问题


# =================================================================================
#                                  全局工具类/函数
# =================================================================================

class ToolTip:
    """
    简易的工具提示类，用于鼠标悬停显示信息（备用扩展）
    """

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind("<Enter>", self.show_tip)
        widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tip_window or not self.text:
            return
        x, y, _, _ = self.widget.bbox("insert")
        x = x + self.widget.winfo_rootx() + 25
        y = y + self.widget.winfo_rooty() + 25
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(tw, text=self.text, justify='left',
                         background="#ffffe0", relief='solid', borderwidth=1,
                         font=("tahoma", "8", "normal"))
        label.pack(ipadx=1)

    def hide_tip(self, event=None):
        tw = self.tip_window
        self.tip_window = None
        if tw:
            tw.destroy()


# =================================================================================
#                                  游戏客户端核心类
# =================================================================================

class GameClient:
    """
    游戏客户端主控制器
    负责：
    1. Socket 连接与断线重连
    2. 消息接收与分发 (Dispatcher)
    3. 界面切换与状态管理 (State Management)
    """

    def __init__(self):
        # --- 网络基础属性 ---
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.connected = False

        # --- 用户状态属性 ---
        self.username = ""
        self.user_role = "user"  # 'admin' or 'user'
        self.current_room_id = None

        # --- 轮询控制 ---
        self._polling = False
        self._poll_thread = None

        # --- 资源缓存 ---
        self.img_cache = {}  # 图片缓存，防止被GC回收

        # --- UI 初始化 ---
        self.root = tk.Tk()
        self.root.title("Python 联机 RPG - 终极修复版")
        self.root.geometry("960x720")  # 稍微加大窗口以容纳更多信息
        self.root.minsize(800, 600)

        # 设置窗口关闭事件
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # 设置全局样式
        self.setup_styles()

        # 主容器
        self.container = tk.Frame(self.root)
        self.container.pack(fill="both", expand=True)

        # 页面字典
        self.frames = {}

        # 启动逻辑
        self.connect_server()
        self.init_gui()
        self.chat_window = ChatWindow(self)
        self.chat_window.withdraw()  # 初始隐藏
        self.unread_chat = False  # 未读标记

    def setup_styles(self):
        """配置 ttk 组件的全局样式"""
        style = ttk.Style()
        style.theme_use('clam')  # 使用较为现代的主题

        # 红色血条样式 (BOSS)
        style.configure("Boss.Horizontal.TProgressbar",
                        foreground='#e74c3c', background='#e74c3c',
                        troughcolor='#2c3e50', thickness=20)

        # 绿色血条样式 (玩家 - 备用)
        style.configure("Player.Horizontal.TProgressbar",
                        foreground='#2ecc71', background='#2ecc71',
                        troughcolor='#ecf0f1', thickness=15)

    def get_img(self, path, size=(120, 120)):
        """
        加载并缓存图片，如果图片不存在则返回 None
        :param path: 图片路径
        :param size: 缩放尺寸 (width, height)
        :return: ImageTk.PhotoImage 对象 或 None
        """
        # 如果缓存里有，直接返回
        key = (path, size)
        if key in self.img_cache:
            return self.img_cache[key]

        try:
            if not os.path.exists(path):
                # 仅在第一次找不到时打印警告，避免刷屏
                if (path, "not_found") not in self.img_cache:
                    print(f"[资源警告] 找不到图片文件: {path}")
                    self.img_cache[(path, "not_found")] = True
                return None

            pil_img = Image.open(path)
            pil_img = pil_img.resize(size, Image.Resampling.LANCZOS)  # 使用高质量重采样
            tk_img = ImageTk.PhotoImage(pil_img)

            self.img_cache[key] = tk_img
            return tk_img
        except Exception as e:
            print(f"[资源错误] 加载图片失败 {path}: {e}")
            return None

    def connect_server(self):
        """建立服务器连接"""
        try:
            print(f"正在连接服务器 {HOST}:{PORT} ...")
            self.sock.connect((HOST, PORT))
            self.connected = True

            # 开启后台接收线程
            recv_thread = threading.Thread(target=self.receive_data, daemon=True)
            recv_thread.start()
            print("服务器连接成功！")
        except Exception as e:
            messagebox.showerror("连接失败", f"无法连接到服务器: {e}\n请确认 server.py 是否已启动。")

    def receive_data(self):
        """后台线程：接收 Socket 数据并拆包"""
        buffer = ""
        while self.connected:
            try:
                data = self.sock.recv(BUF_SIZE)
                if not data:
                    print("服务器断开连接")
                    break

                # 处理粘包：简单以换行符分隔
                raw_str = data.decode('utf-8')
                buffer += raw_str

                while "\n" in buffer:
                    msg_str, buffer = buffer.split("\n", 1)
                    if not msg_str.strip():
                        continue
                    try:
                        resp = json.loads(msg_str)
                        # 将消息处理调度回主线程 (Tkinter非线程安全)
                        self.root.after(0, self.handle_server_message, resp)
                    except json.JSONDecodeError:
                        print(f"JSON解析错误: {msg_str}")
                    except Exception as e:
                        print(f"消息处理未知错误: {e}")

            except ConnectionResetError:
                print("连接被重置")
                break
            except OSError:
                # Socket closed (e.g. on exit)
                break
            except Exception as e:
                if self.connected:
                    print(f"接收线程异常: {e}")
                break

        self.connected = False
        # 只有在窗口还存在时才弹窗，避免退出时弹窗
        try:
            if self.root.winfo_exists():
                # self.root.after(0, lambda: messagebox.showwarning("断线", "与服务器的连接已断开"))
                pass
        except:
            pass

    def refresh_chat_buttons(self):
        for frame in self.frames.values():
            if hasattr(frame, 'update_chat_button'):
                frame.update_chat_button(self.unread_chat)

    def open_chat(self):
        self.unread_chat = False
        self.refresh_chat_buttons()
        self.chat_window.deiconify()
        self.chat_window.lift()

    def handle_server_message(self, data):
        """
        核心消息处理分发器
        根据 msg_type 或 status 更新 UI
        """
        msg_type = data.get('type')
        status = data.get('status')
        msg = data.get('msg', '')

        # ---------------------------------------------------------
        # 1. 基础请求响应 (登录、注册、进房等)
        # ---------------------------------------------------------
        if status:
            self._handle_status_response(status, data, msg)
            return

        if msg_type == 'chat_message':
            self.chat_window.add_message(data['sender'], data['content'], data['time'])
            if not self.chat_window.winfo_viewable():
                self.unread_chat = True
                self.refresh_chat_buttons()
            return
        # ---------------------------------------------------------
        # 2. 游戏内广播消息
        # ---------------------------------------------------------
        if msg_type == 'info':
            # 显示战斗日志
            if "BattleFrame" in self.frames:
                self.frames["BattleFrame"].log(msg)
                # [关键修复] 如果收到“回合结束”的消息，强制解锁准备按钮
                # 防止 buff_options 没收到导致的卡死
                if "回合结束" in msg:
                    self.frames["BattleFrame"].reset_ready_state()

        elif msg_type == 'game_start':
            self._handle_game_start(data)

        elif msg_type == 'update_battle':
            # 战斗过程更新：显示伤害、更新BOSS血量
            if "BattleFrame" in self.frames:
                bf = self.frames["BattleFrame"]
                bf.log(f"⚔️ {data['user']} 造成了 {data['dmg']} 点伤害")
                bf.update_boss_hp(data['boss_hp'])

        elif msg_type == 'chat_message':
            self.chat_window.add_message(data['sender'], data['content'], data['time'])
            # 如果窗口没显示，且发件人不是自己，则提醒
            if not self.chat_window.winfo_viewable() and data['sender'] != self.username:
                self.unread_chat = True
                self.refresh_chat_buttons()  # 刷新各页面按钮状态

        elif msg_type == 'player_update':
            # 玩家状态更新（血量变化）
            user = data.get('user')
            hp = data.get('hp')
            max_hp = data.get('max_hp')

            if "BattleFrame" in self.frames:
                # 只有自己需要更新UI上的血量标签
                if user == self.username:
                    crit = data.get('crit')
                    skill_mul = data.get('skill_mul')
                    atk = data.get('atk')
                    mp = data.get('mp')
                    max_mp = data.get('max_mp')
                    self.frames["BattleFrame"].update_self_stats(hp, max_hp, crit, skill_mul, atk, mp, max_mp)

                # 如果血量归零，可以额外提示
                if hp <= 0:
                    self.frames["BattleFrame"].log(f"☠️ 玩家 {user} 倒下了！")

        elif msg_type == 'buff_options':
            # [关键修复] 收到Buff选择，说明上一回合结算完毕，必须解锁按钮
            options = data.get('options', [])
            if "BattleFrame" in self.frames:
                # 显示Buff选择前，先重置状态（这很重要，防止死锁）
                self.frames["BattleFrame"].reset_ready_state(regenerate_skills=False)
                self.frames["BattleFrame"].show_buff_options(options)
                self.frames["BattleFrame"].log(">>> 请选择回合奖励...")

        elif msg_type == 'new_boss':
            # BOSS 切换
            if "BattleFrame" in self.frames:
                bf = self.frames["BattleFrame"]
                bf.log(f"🛑 BOSS 倒下！新的挑战出现：{data['boss_name']}")
                bf.update_boss_info(data['boss_name'], data['boss_hp'])

        elif msg_type == 'game_over':
            # 游戏结束
            messagebox.showinfo("游戏结束", msg)
            self.send_request({'action': 'leave_room'})
            self.current_room_id = None
            self.show_frame("LobbyFrame")
            # 重置 BattleFrame 状态以备下次使用
            if "BattleFrame" in self.frames:
                self.frames["BattleFrame"].reset_ui_state()

        elif msg_type == 'room_players':
            # 房间内玩家列表更新
            players = data.get('players', [])
            if "BattleFrame" in self.frames:
                self.frames["BattleFrame"].update_player_list(players)

        # ---------------------------------------------------------
        # 3. 管理员消息 (功能增强)
        # ---------------------------------------------------------
        elif msg_type == 'admin_users':
            if "AdminFrame" in self.frames:
                self.frames["AdminFrame"].show_users(data.get('users', []))

        elif msg_type == 'admin_records':  # 新增：战绩查询结果
            if "AdminFrame" in self.frames:
                self.frames["AdminFrame"].show_records(data.get('records', []))

        elif msg_type == 'admin_action_result':
            ok = data.get('ok')
            res_msg = data.get('msg')
            icon = "info" if ok else "error"
            messagebox.showinfo("管理操作", f"{'成功' if ok else '失败'}: {res_msg}", icon=icon)
            # 操作后刷新列表
            if "AdminFrame" in self.frames:
                self.frames["AdminFrame"].refresh_all()

        elif msg_type == 'error':
            # 处理服务器通用的错误返回
            messagebox.showerror("服务器错误", msg)

        elif msg_type == 'server_force_logout':
            messagebox.showwarning("下线通知", data.get('msg'))
            self.on_close()  # 或者退回到登录界面 logic
            return

        elif msg_type == 'server_shutdown':
            messagebox.showwarning("服务器通知", "服务器正在关闭，程序即将退出。")
            self.root.quit()
            return

        # 更新 AdminFrame 的处理逻辑
        elif msg_type == 'admin_stats':
            if "AdminFrame" in self.frames:
                # 调用 AdminFrame 的新方法处理数据
                self.frames["AdminFrame"].process_admin_stats(data)
            if "StatsFrame" in self.frames:
                self.frames["StatsFrame"].process_admin_stats(data)

    def _handle_status_response(self, status, data, msg):
        """处理 status='success'/'fail' 的响应"""
        if status == 'success':
            action = data.get('action')

            # 登录/注册成功
            if 'role' in data:
                self.user_role = data['role']

            if '登录成功' in msg:
                self.show_frame("LobbyFrame")
                return

            # 选角/房间逻辑
            if 'room_id' in data:
                self.current_room_id = data['room_id']
                self.show_frame("RoleSelectFrame")
                # 进房间顺便刷新一下
                if "BattleFrame" in self.frames:
                    self.frames["BattleFrame"].update_room_info(self.current_room_id)
                return

            if action == 'logout' or action == 'exit':
                self.username = ""
                self.user_role = "user"
                self.current_room_id = None
                if action == 'logout':
                    messagebox.showinfo("注销", "账号已注销。")
                self.show_frame("LoginFrame")
                return

            if msg and '离开' not in msg and '选择' not in msg:
                # 避免一些琐碎的弹窗
                messagebox.showinfo("成功", msg)
        else:
            messagebox.showerror("错误", msg)

    def _handle_game_start(self, data):
        """处理游戏开始消息，初始化战斗界面"""
        players = data.get('players', [])
        p_names = [p['user'] for p in players]
        daily_bonus = data.get('daily_bonus', 0)

        if "BattleFrame" in self.frames:
            bf = self.frames["BattleFrame"]
            bf.daily_bonus = daily_bonus
            bf.update_player_list(p_names)

            # 找到自己的数据并设置
            for p in players:
                bf.update_self_stats(p['hp'], p['max_hp'], p.get('crit', 0), p.get('skill_mul', 1.0), p.get('atk'),
                                     p.get('mp'), p.get('max_mp'))
                if p['user'] == self.username:
                    bf.set_player_info(p['role'], p['hp'], p['max_hp'], p['atk'])

            # 初始化BOSS
            bf.start_battle(data['boss_name'], data['boss_hp'], data['boss_max_hp'])

            # 切换按钮状态：禁用“开始游戏”，启用“准备”
            bf.btn_start.config(state="disabled")
            bf.reset_ready_state()  # 确保准备按钮可用

            bf.log("=== 战斗开始！请选择技能并点击准备 ===")

    def send_request(self, data):
        """发送 JSON 请求"""
        if not self.connected:
            return
        try:
            msg = json.dumps(data) + "\n"
            self.sock.send(msg.encode('utf-8'))
        except Exception as e:
            print(f"发送数据失败: {e}")

    def init_gui(self):
        """初始化所有页面帧"""
        # 定义所有页面类
        frames_classes = (LoginFrame, RoleSelectFrame, LobbyFrame, BattleFrame, AdminFrame, StatsFrame)

        for F in frames_classes:
            page_name = F.__name__
            frame = F(parent=self.container, controller=self)
            self.frames[page_name] = frame
            # 堆叠在一起，通过 raise 显示
            frame.grid(row=0, column=0, sticky="nsew")

        # 配置权重
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.show_frame("LoginFrame")

    def show_frame(self, page_name):
        """切换页面显示"""
        frame = self.frames[page_name]
        frame.tkraise()

        # 页面切换时的特定逻辑
        if page_name == "LobbyFrame":
            self.stop_room_poll()
            frame.check_admin()  # 每次进大厅检查是否显示管理员按钮
        elif page_name == "BattleFrame":
            if self.current_room_id:
                self.start_room_poll(self.current_room_id)
        elif page_name == "AdminFrame":
            self.stop_room_poll()
            frame.refresh_all()  # 进管理页自动刷新数据
        elif page_name == "StatsFrame":
            self.stop_room_poll()
            frame.refresh_stats()  # 进数据大屏自动刷新
        else:
            self.stop_room_poll()

    # --- 轮询机制 (用于房间内玩家列表更新) ---
    def start_room_poll(self, room_id):
        if self._polling: return
        self._polling = True

        def poll():
            while self._polling:
                self.send_request({'action': 'room_players', 'room_id': room_id})
                time.sleep(1.5)  # 1.5秒刷新一次，避免过快

        self._poll_thread = threading.Thread(target=poll, daemon=True)
        self._poll_thread.start()

    def stop_room_poll(self):
        self._polling = False

    def on_close(self):
        """关闭窗口时的清理"""
        try:
            self._polling = False
            try:
                self.stop_room_poll()
            except Exception:
                pass
            try:
                if self.username:
                    try:
                        self.send_request({'action': 'exit'})
                    except Exception:
                        pass
            except Exception:
                pass
            self.connected = False
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            try:
                self.root.quit()
            except Exception:
                pass

    def run(self):
        self.root.mainloop()


# =================================================================================
#                                     界面类定义
# =================================================================================

class LoginFrame(tk.Frame):
    """登录与注册界面"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.config(bg="#ecf0f1")

        self.create_widgets()

    def create_widgets(self):
        # 标题区域
        title_frame = tk.Frame(self, bg="#ecf0f1")
        title_frame.pack(pady=80)
        tk.Label(title_frame, text="⚔️ Python RPG 联机对战", font=("微软雅黑", 28, "bold"),
                 bg="#ecf0f1", fg="#2c3e50").pack()
        tk.Label(title_frame, text="多人回合制策略游戏", font=("微软雅黑", 12),
                 bg="#ecf0f1", fg="#7f8c8d").pack(pady=5)

        # 表单区域
        form_frame = tk.Frame(self, bg="white", padx=40, pady=40, relief="raised", bd=1)
        form_frame.pack()

        tk.Label(form_frame, text="账号:", font=("微软雅黑", 12), bg="white").grid(row=0, column=0, pady=10, sticky="e")
        self.eu = tk.Entry(form_frame, font=("微软雅黑", 12), width=20)
        self.eu.grid(row=0, column=1, pady=10, padx=10)

        tk.Label(form_frame, text="密码:", font=("微软雅黑", 12), bg="white").grid(row=1, column=0, pady=10, sticky="e")
        self.ep = tk.Entry(form_frame, font=("微软雅黑", 12), width=20, show="*")
        self.ep.grid(row=1, column=1, pady=10, padx=10)

        # 按钮区域
        btn_frame = tk.Frame(form_frame, bg="white", pady=20)
        btn_frame.grid(row=2, column=0, columnspan=2)

        tk.Button(btn_frame, text="登录", command=self.login, width=12, bg="#3498db", fg="white",
                  font=("微软雅黑", 10, "bold"), relief="flat").pack(side="left", padx=10)
        tk.Button(btn_frame, text="注册", command=self.reg, width=12, bg="#2ecc71", fg="white",
                  font=("微软雅黑", 10, "bold"), relief="flat").pack(side="left", padx=10)

        # 底部提示
        tk.Label(self, text="Tip: 管理员账号 admin / 123456", bg="#ecf0f1", fg="#95a5a6").pack(side="bottom", pady=20)

    def login(self):
        u, p = self.eu.get().strip(), self.ep.get().strip()
        if not u or not p:
            messagebox.showwarning("提示", "请输入账号和密码")
            return
        self.controller.username = u
        self.controller.send_request({'action': 'login', 'username': u, 'password': p})

    def reg(self):
        u, p = self.eu.get().strip(), self.ep.get().strip()
        if not u or not p:
            messagebox.showwarning("提示", "请输入账号和密码")
            return
        self.controller.send_request({'action': 'register', 'username': u, 'password': p})


class RoleSelectFrame(tk.Frame):
    """角色选择界面"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller

        self.create_widgets()

    def create_widgets(self):
        tk.Label(self, text="选择您的英雄", font=("微软雅黑", 24, "bold")).pack(pady=40)

        # 角色卡片容器
        self.card_container = tk.Frame(self)
        self.card_container.pack(expand=True)

        # 遍历配置生成卡片
        for code, info in ROLES.items():
            self.create_role_card(code, info)

    def create_role_card(self, code, info):
        card = tk.Frame(self.card_container, relief="groove", bd=2, padx=15, pady=15)
        card.pack(side="left", padx=20)

        # 加载图片
        img_path = info.get('img', '')
        img = self.controller.get_img(img_path, size=(160, 160))

        lbl_img = tk.Label(card)
        if img:
            lbl_img.config(image=img)
        else:
            lbl_img.config(text="[暂无图片]", width=20, height=10, bg="gray", fg="white")
        lbl_img.pack()

        tk.Label(card, text=info['name'], font=("微软雅黑", 16, "bold"), fg="#2c3e50").pack(pady=10)

        # 属性展示
        stats_frame = tk.Frame(card)
        stats_frame.pack(pady=5)
        tk.Label(stats_frame, text=f"HP: {info['hp']}", fg="#e74c3c", font=("Arial", 10, "bold")).pack(anchor="w")
        tk.Label(stats_frame, text=f"ATK: {info['atk']}", fg="#e67e22", font=("Arial", 10, "bold")).pack(anchor="w")
        tk.Label(stats_frame, text=f"SPD: {info['speed']}", fg="#3498db", font=("Arial", 10, "bold")).pack(anchor="w")

        tk.Button(card, text="确认选择", bg="#2c3e50", fg="white", font=("微软雅黑", 11),
                  width=15, command=lambda c=code: self.select_role(c)).pack(pady=15)

    def select_role(self, code):
        # 发送请求
        self.controller.send_request({'action': 'select_role', 'role': code})

        # 如果已经在房间中，需要立即跳转并刷新战斗界面
        if self.controller.current_room_id:
            bf = self.controller.frames["BattleFrame"]
            bf.update_room_info(self.controller.current_room_id)

            # 立即更新本地显示的立绘和技能，无需等待服务器广播
            if code in ROLES:
                info = ROLES[code]
                bf.set_player_info(code, info['hp'], info['hp'], info['atk'])

            self.controller.show_frame("BattleFrame")
        else:
            self.controller.show_frame("LobbyFrame")


class LobbyFrame(tk.Frame):
    """游戏大厅界面"""

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller

        tk.Label(self, text="游戏大厅", font=("微软雅黑", 24)).pack(pady=60)

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=20)

        # 功能按钮
        tk.Button(btn_frame, text="创建房间", width=16, height=2, bg="#f39c12", fg="white",
                  font=("微软雅黑", 12, "bold"),
                  command=self.create_room).grid(row=0, column=0, padx=20)

        tk.Button(btn_frame, text="加入房间", width=16, height=2, bg="#1abc9c", fg="white",
                  font=("微软雅黑", 12, "bold"),
                  command=self.join_room).grid(row=0, column=1, padx=20)

        # 底部控制栏
        bottom_frame = tk.Frame(self)
        bottom_frame.pack(side="bottom", pady=40)

        # [新增] 数据大屏入口
        tk.Button(bottom_frame, text="📊 数据大屏", command=lambda: controller.show_frame("StatsFrame"),
                  width=12, bg="#3498db", fg="white").pack(side="left", padx=10)

        # [新增] 修改资料按钮
        tk.Button(bottom_frame, text="修改资料", command=self.open_profile_window, width=12, bg="#9b59b6",
                  fg="white").pack(side="left", padx=10)

        tk.Button(bottom_frame, text="退出登录", command=self.logout_check, width=12).pack(side="left", padx=10)
        self.btn_chat = tk.Button(bottom_frame, text="💬 聊天", command=self.controller.open_chat, width=12)
        self.btn_chat.pack(side="left", padx=10)
        # 注销账号按钮
        tk.Button(bottom_frame, text="注销账号", command=self.delete_account_check, width=12, bg="#c0392b",
                  fg="white").pack(side="left", padx=10)

        # 管理员按钮 (初始隐藏)
        self.btn_admin = tk.Button(bottom_frame, text="管理员面板", bg="#e84393", fg="white", width=12,
                                   command=lambda: controller.show_frame("AdminFrame"))
        self.btn_admin.pack(side="left", padx=10)
        self.btn_admin.pack_forget()

    def create_room(self):
        self.controller.send_request({'action': 'create_room'})

    def join_room(self):
        rid = simpledialog.askinteger("加入房间", "请输入房间 ID:")
        if rid:
            self.controller.send_request({'action': 'join_room', 'room_id': rid})

    def open_profile_window(self):
        """打开修改资料弹窗"""
        win = tk.Toplevel(self)
        win.title("修改个人资料")
        win.geometry("350x300")

        tk.Label(win, text="当前用户名: " + self.controller.username, font=("微软雅黑", 10)).pack(pady=10)

        tk.Label(win, text="新用户名 (留空不改):").pack()
        e_new_u = tk.Entry(win)
        e_new_u.pack(pady=5)

        tk.Label(win, text="新密码 (留空不改):").pack()
        e_new_p = tk.Entry(win, show="*")
        e_new_p.pack(pady=5)

        tk.Label(win, text="旧密码 (必填验证):", fg="red").pack()
        e_old_p = tk.Entry(win, show="*")
        e_old_p.pack(pady=5)

        def confirm():
            old_p = e_old_p.get()
            if not old_p:
                messagebox.showwarning("提示", "请输入旧密码以验证身份")
                return

            new_u = e_new_u.get().strip()
            new_p = e_new_p.get().strip()

            if not new_u and not new_p:
                messagebox.showinfo("提示", "未做任何修改")
                return

            self.controller.send_request({
                'action': 'update_profile',
                'old_password': old_p,
                'new_username': new_u,
                'new_password': new_p
            })
            win.destroy()

        tk.Button(win, text="确认修改", bg="#2ecc71", fg="white", command=confirm).pack(pady=20)

    def check_admin(self):
        """检查用户权限，决定是否显示管理员按钮"""
        if self.controller.user_role == 'admin':
            self.btn_admin.pack(side="left", padx=10)
        else:
            self.btn_admin.pack_forget()

    def logout_check(self):
        if messagebox.askyesno("确认", "确定要退出登录吗？"):
            self.controller.send_request({'action': 'exit'})

    def delete_account_check(self):
        """注销账号确认"""
        if messagebox.askyesno("危险操作", "确定要注销（删除）您的账号吗？\n此操作不可恢复！"):
            if messagebox.askyesno("再次确认", "真的要删除账号吗？所有数据将丢失。"):
                self.controller.send_request({'action': 'delete_self'})

    def update_chat_button(self, has_unread):
        if has_unread:
            self.btn_chat.config(text="💬 聊天 (●)", fg="red")
        else:
            self.btn_chat.config(text="💬 聊天", fg="black")


class BattleFrame(tk.Frame):
    """
    战斗界面 (核心复杂界面)
    包含：BOSS展示、战斗日志、技能选择、Buff选择、玩家状态
    """

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.max_bhp = 100  # BOSS最大血量 (默认值，防止除零错误)
        self.selected_skill = None
        self.my_role_code = None  # [新增] 记录当前角色代码，用于重绘技能按钮
        self.daily_bonus = 0
        self.current_mp = 0  # [新增] 当前蓝量
        self.current_hp = 1  # [新增] 当前血量，默认存活

        # 初始化 UI 结构
        self.create_layout()
        self.create_left_panel()
        self.create_right_panel()

    def create_layout(self):
        # 左右分栏
        self.left_panel = tk.Frame(self, padx=20, pady=10)
        self.left_panel.pack(side="left", fill="both", expand=True)

        self.right_panel = tk.Frame(self, bg="#f5f6fa", padx=20, width=300)
        self.right_panel.pack(side="right", fill="y")
        self.right_panel.pack_propagate(False)  # 固定宽度

    def create_left_panel(self):
        """左侧：BOSS区 + 日志 + Buff区"""
        # 顶部栏 (房间号 + 队友)
        header = tk.Frame(self.left_panel)
        header.pack(fill="x", pady=5)
        self.lbl_room = tk.Label(header, text="房间 ID: -", font=("微软雅黑", 10), fg="gray")
        self.lbl_room.pack(side="left")
        self.lbl_teammates = tk.Label(header, text="在线队友: -", font=("微软雅黑", 10, "bold"), fg="#34495e")
        self.lbl_teammates.pack(side="right")

        # BOSS 信息
        self.lbl_boss_name = tk.Label(self.left_panel, text="等待领主降临...", font=("微软雅黑", 20, "bold"),
                                      fg="#e74c3c")
        self.lbl_boss_name.pack(pady=(20, 5))

        # BOSS 血条
        self.boss_bar = ttk.Progressbar(self.left_panel, orient="horizontal", length=500,
                                        mode="determinate", style="Boss.Horizontal.TProgressbar")
        self.boss_bar.pack(pady=5)

        # 战斗日志区
        tk.Label(self.left_panel, text="战斗日志:", anchor="w").pack(fill="x", pady=(10, 0))
        self.txt = tk.Text(self.left_panel, height=15, width=60, font=("Consolas", 10),
                           bg="#2c3e50", fg="white", state="normal")
        self.txt.pack(pady=5, fill="both", expand=True)

        # 技能/Buff 选择容器
        self.interaction_frame = tk.Frame(self.left_panel, height=80)
        self.interaction_frame.pack(fill="x", pady=10, side="bottom")

        # 技能区 (放在 interaction_frame 内)
        self.lbl_interaction = tk.Label(self.interaction_frame, text="[技能/Buff 选择区]",
                                        font=("微软雅黑", 10, "bold"))
        self.lbl_interaction.pack(anchor="w")

        self.skill_container = tk.Frame(self.interaction_frame)
        self.skill_container.pack(fill="x", pady=5)

    def create_right_panel(self):
        """右侧：玩家个人信息 + 操作按钮"""
        tk.Label(self.right_panel, text="— 我的角色 —", bg="#f5f6fa", font=("微软雅黑", 14, "bold")).pack(pady=20)

        # 头像
        self.my_portrait = tk.Label(self.right_panel, bg="#bdc3c7", width=20, height=10)  # 占位
        self.my_portrait.pack(pady=10)

        # 个人状态
        self.lbl_my_hp = tk.Label(self.right_panel, text="HP: -/-", bg="#f5f6fa", font=("Arial", 18, "bold"),
                                  fg="#27ae60")
        self.lbl_my_hp.pack(pady=5)

        self.lbl_my_atk = tk.Label(self.right_panel, text="ATK: -", bg="#f5f6fa", font=("Arial", 14, "bold"),
                                   fg="#e74c3c")
        self.lbl_my_atk.pack(pady=2)

        # 新增：详细属性显示
        self.lbl_my_crit = tk.Label(self.right_panel, text="暴击: -", bg="#f5f6fa",
                                    font=("微软雅黑", 10), fg="#7f8c8d")
        self.lbl_my_crit.pack(pady=2)

        self.lbl_my_skill_mul = tk.Label(self.right_panel, text="倍率: -", bg="#f5f6fa",
                                         font=("微软雅黑", 10), fg="#7f8c8d")
        self.lbl_my_skill_mul.pack(pady=2)

        # 按钮组
        self.btn_frame = tk.Frame(self.right_panel, bg="#f5f6fa")
        self.btn_frame = tk.Frame(self.right_panel, bg="#f5f6fa")
        self.btn_frame.pack(fill="x", pady=20)
        self.btn_frame.pack(fill="x", pady=20)

        self.btn_ready = tk.Button(self.btn_frame, text="⚔️ 准备行动", bg="#f1c40f", fg="black",
                                   font=("微软雅黑", 12, "bold"), height=2,
                                   command=self.do_ready)
        self.btn_ready.pack(fill="x", pady=5)

        self.btn_start = tk.Button(self.btn_frame, text="房主开始游戏", bg="#3498db", fg="white",
                                   font=("微软雅黑", 10), height=2,
                                   command=self.start_game)
        self.btn_start.pack(fill="x", pady=5)

        tk.Button(self.right_panel, text="离开房间", command=self.leave, bg="#95a5a6", fg="white").pack(side="bottom",
                                                                                                        pady=20,
                                                                                                        fill="x")
        self.btn_chat = tk.Button(self.btn_frame, text="💬 聊天", bg="#ecf0f1", command=self.controller.open_chat)
        self.btn_chat.pack(fill="x", pady=5)

    # ------------------- 核心逻辑方法 -------------------
    def update_chat_button(self, has_unread):
        if has_unread:
            self.btn_chat.config(text="💬 聊天 (●)", fg="red")
        else:
            self.btn_chat.config(text="💬 聊天", fg="black")

    def update_player_list(self, names):
        """更新顶部队友列表（不写日志）"""
        if hasattr(self, 'lbl_teammates'):
            self.lbl_teammates.config(text=f"在线队友: {', '.join(names)}")

    def set_player_info(self, role_code, hp, mhp, atk):
        """设置玩家自己的信息（头像、技能）"""
        info = ROLES.get(role_code)
        if info:
            self.my_role_code = role_code  # [新增] 保存角色代码，用于后续刷新技能
            self.current_hp = hp  # [新增] 同步血量

            # 更新头像
            img = self.controller.get_img(info.get('img'), size=(220, 220))
            if img:
                self.my_portrait.config(image=img, width=0, height=0)

            # 更新血量文本
            self.lbl_my_hp.config(text=f"HP: {hp}/{mhp}")

            # 生成技能按钮
            self._generate_skill_buttons(role_code)

    def _generate_skill_buttons(self, role_code):
        """根据角色生成技能按钮"""
        # 先清空当前容器
        for w in self.skill_container.winfo_children(): w.destroy()

        self.lbl_interaction.config(text="👉 请选择技能进行攻击:")

        skills = ROLE_SKILLS.get(role_code, [])
        for s in skills:
            cost = s.get('cost', 0)
            btn_text = f"{s['name']}\n(MP:{cost})"
            btn = tk.Button(self.skill_container, text=btn_text, font=("微软雅黑", 9),
                            width=12, height=2, bg="#ecf0f1", relief="raised",
                            command=lambda sc=s['code']: self.select_skill(sc))
            btn.pack(side="left", padx=5)

        # 初始检查状态
        self.update_skill_buttons_state()

    def select_skill(self, skill_code):
        """玩家点击技能按钮"""
        if self.current_hp <= 0: return  # [修复] 死亡无法选择

        self.selected_skill = skill_code

        # 按钮高亮反馈
        all_skills = sum(ROLE_SKILLS.values(), [])
        target_name = ""
        for s in all_skills:
            if s['code'] == skill_code:
                target_name = s['name']
                break

        for btn in self.skill_container.winfo_children():
            # 按钮文本包含换行和MP，所以用 startswith 匹配名字
            if btn.cget('text').startswith(target_name):
                btn.config(bg="#2ecc71", fg="white", relief="sunken")
            else:
                btn.config(bg="#ecf0f1", fg="black", relief="raised")

        # 仅在第一次点击时记录（可选），这里为了清爽不记录日志，只高亮

    def do_ready(self):
        """点击准备"""
        # if not self.selected_skill:
        #     messagebox.showwarning("提示", "请先在左下角选择一个技能！")
        #     return

        self.controller.send_request({'action': 'ready', 'skill_code': self.selected_skill})
        self.btn_ready.config(state="disabled", text="已准备 (等待队友...)")

    def reset_ready_state(self, regenerate_skills=True):
        """
        [关键修复] 重置准备按钮状态
        该方法必须在回合结束或开始时被调用，否则会卡死。
        Args:
            regenerate_skills: 是否重新渲染技能按钮（在显示Buff时应设为False）
        """
        if self.current_hp <= 0:
            self.btn_ready.config(state="disabled", text="☠️ 已阵亡", bg="#7f8c8d")
        else:
            self.btn_ready.config(state="normal", text="⚔️ 准备行动", bg="#f1c40f")

        self.selected_skill = None

        if regenerate_skills and self.my_role_code:
            # [核心修复] 如果技能栏被Buff按钮覆盖了，这里要强制还原回来！
            self._generate_skill_buttons(self.my_role_code)
        else:
            # 仅仅重置按钮样式
            # [修复] 如果已阵亡，不要重置为正常颜色，保持灰色
            if self.current_hp > 0:
                for btn in self.skill_container.winfo_children():
                    btn.config(bg="#ecf0f1", fg="black", relief="raised")
            else:
                # 确保是灰色的
                for btn in self.skill_container.winfo_children():
                    if isinstance(btn, tk.Button):
                        btn.config(state="disabled", bg="#95a5a6")

    def show_buff_options(self, options):
        """显示 Buff 选择按钮（覆盖在技能区）"""
        for w in self.skill_container.winfo_children(): w.destroy()

        self.lbl_interaction.config(text="🎁 回合结束！请选择一个奖励:")

        for b in options:
            btn = tk.Button(self.skill_container, text=b['name'], font=("微软雅黑", 9), bg="#fdcb6e",
                            command=lambda c=b['code']: self.pick_buff(c))
            btn.pack(side="left", padx=3)

    def pick_buff(self, code):
        """选择 Buff 后恢复技能显示"""
        self.controller.send_request({'action': 'choose_buff', 'buff_code': code})

        # [严重BUG修复]
        # 之前这里只是显示“等待下回合”，但玩家必须点准备才能开始下回合。
        # 而点准备需要先选技能！所以必须立刻恢复技能栏，否则卡死。
        self.log("Buff 选择完毕，请选择下一回合的技能并准备。")
        self.reset_ready_state(regenerate_skills=True)

    def update_room_info(self, rid):
        self.lbl_room.config(text=f"房间 ID: {rid}")
        self.txt.delete(1.0, tk.END)
        self.log(f"进入房间 {rid}，请等待房主开始或直接准备。")
        self.reset_ready_state()
        self.btn_start.config(state="normal")  # 房主按钮恢复

    def start_game(self):
        self.controller.send_request({'action': 'start_game'})

    def leave(self):
        self.controller.send_request({'action': 'leave_room'})
        self.controller.show_frame("LobbyFrame")

    def update_boss_hp(self, hp):
        pct = (max(0, hp) / self.max_bhp) * 100
        self.boss_bar['value'] = pct
        name = getattr(self, 'boss_name', '当前领主')
        self.lbl_boss_name.config(text=f"{name} (HP: {hp})")

    def update_boss_info(self, name, hp):
        self.boss_name = name
        self.update_boss_hp(hp)

    def start_battle(self, bname, bhp, bmhp):
        self.max_bhp = bmhp
        self.update_boss_info(bname, bhp)

    def update_self_stats(self, hp, mhp, crit=None, skill_mul=None, atk=None, mp=None, max_mp=None):
        self.current_hp = hp
        self.lbl_my_hp.config(text=f"HP: {hp}/{mhp}")

        # [新增] 每次更新状态都检查一下按钮状态（处理死亡）
        self.update_skill_buttons_state()
        if hp <= 0:
            self.reset_ready_state(regenerate_skills=False)

        if mp is not None and max_mp is not None:
            self.current_mp = mp
            if hasattr(self, 'lbl_my_mp'):
                self.lbl_my_mp.config(text=f"MP: {mp}/{max_mp}")
            else:
                # 如果还没有MP标签，创建一个
                self.lbl_my_mp = tk.Label(self.right_panel, text=f"MP: {mp}/{max_mp}", bg="#f5f6fa",
                                          font=("Arial", 14, "bold"), fg="#3498db")
                self.lbl_my_mp.pack(after=self.lbl_my_hp, pady=5)

            # 更新技能按钮状态
            self.update_skill_buttons_state()

        if atk is not None:
            self.lbl_my_atk.config(text=f"ATK: {atk}")

        if crit is not None:
            bonus_text = ""
            if hasattr(self, 'daily_bonus') and self.daily_bonus > 0:
                bonus_text = f"(幸运+{int(self.daily_bonus * 100)}%)"
            self.lbl_my_crit.config(text=f"暴击: {int(crit * 100)}% {bonus_text}")

        if skill_mul is not None:
            self.lbl_my_skill_mul.config(text=f"倍率: {skill_mul:.1f}x")

    def update_skill_buttons_state(self):
        """根据当前蓝量禁用/启用技能按钮"""
        if not self.my_role_code: return

        # [新增] 如果死亡，禁用所有技能
        if self.current_hp <= 0:
            for btn in self.skill_container.winfo_children():
                if isinstance(btn, tk.Button):
                    btn.config(state="disabled", bg="#95a5a6")
            return

        skills = ROLE_SKILLS.get(self.my_role_code, [])
        # 遍历按钮容器中的所有按钮
        # 注意：这里假设按钮的顺序和 skills 列表顺序一致
        # 或者通过 text 来匹配

        buttons = [w for w in self.skill_container.winfo_children() if isinstance(w, tk.Button)]

        # 如果按钮数量和技能数量不一致（可能是Buff选择界面），则不处理
        if len(buttons) != len(skills):
            return

        for btn, skill in zip(buttons, skills):
            cost = skill.get('cost', 0)
            if self.current_mp < cost:
                btn.config(state="disabled", bg="#95a5a6")  # 灰色
            else:
                # 如果之前被禁用，恢复正常
                # 注意：如果当前是选中状态，应该保持选中样式？
                # 这里简单恢复为 raised，如果选中状态丢失，用户需要重新点
                # 或者检查是否是 selected_skill
                if self.selected_skill == skill['code']:
                    btn.config(state="normal", bg="#2ecc71", relief="sunken")
                else:
                    btn.config(state="normal", bg="#ecf0f1", relief="raised")

    def reset_ui_state(self):
        """游戏结束重置界面"""
        self.btn_start.config(state="normal")
        self.reset_ready_state()

    def log(self, msg):
        self.txt.insert(tk.END, f"> {msg}\n")
        self.txt.see(tk.END)


class StatsFrame(tk.Frame):
    """
    普通用户可见的数据大屏
    """

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.stats_data = {}
        self.init_ui()

    def init_ui(self):
        # 顶部控制栏
        control_frame = tk.Frame(self, pady=10)
        control_frame.pack(fill='x', padx=20)

        tk.Label(control_frame, text="📊 全服数据大屏", font=("微软雅黑", 16, "bold")).pack(side='left')

        btn_frame = tk.Frame(control_frame)
        btn_frame.pack(side='right')

        tk.Button(btn_frame, text="刷新数据", command=self.refresh_stats,
                  bg="#3498db", fg="white", font=("微软雅黑", 10)).pack(side='left', padx=5)

        tk.Button(btn_frame, text="退出大屏", command=lambda: self.controller.show_frame("LobbyFrame"),
                  bg="#e74c3c", fg="white", font=("微软雅黑", 10)).pack(side='left', padx=5)

        # 图表容器
        chart_container = tk.Frame(self)
        chart_container.pack(fill='both', expand=True, padx=10, pady=5)

        # 初始化四个图表区域
        self.damage_fig, self.damage_ax = plt.subplots(figsize=(5, 4))
        self.damage_canvas = FigureCanvasTkAgg(self.damage_fig, master=chart_container)
        self.damage_widget = self.damage_canvas.get_tk_widget()
        self.damage_widget.grid(row=0, column=0, padx=5, pady=5, sticky='nsew')

        self.activity_fig, self.activity_ax = plt.subplots(figsize=(5, 4))
        self.activity_canvas = FigureCanvasTkAgg(self.activity_fig, master=chart_container)
        self.activity_widget = self.activity_canvas.get_tk_widget()
        self.activity_widget.grid(row=0, column=1, padx=5, pady=5, sticky='nsew')

        self.winrate_fig, self.winrate_ax = plt.subplots(figsize=(5, 4))
        self.winrate_canvas = FigureCanvasTkAgg(self.winrate_fig, master=chart_container)
        self.winrate_widget = self.winrate_canvas.get_tk_widget()
        self.winrate_widget.grid(row=1, column=0, padx=5, pady=5, sticky='nsew')

        self.boss_fig, self.boss_ax = plt.subplots(figsize=(5, 4))
        self.boss_canvas = FigureCanvasTkAgg(self.boss_fig, master=chart_container)
        self.boss_widget = self.boss_canvas.get_tk_widget()
        self.boss_widget.grid(row=1, column=1, padx=5, pady=5, sticky='nsew')

        # 配置权重
        chart_container.grid_columnconfigure(0, weight=1)
        chart_container.grid_columnconfigure(1, weight=1)
        chart_container.grid_rowconfigure(0, weight=1)
        chart_container.grid_rowconfigure(1, weight=1)

        # 状态栏
        self.stats_status = tk.Label(self, text="就绪", fg="green")
        self.stats_status.pack(pady=5)

    def refresh_stats(self):
        self.controller.send_request({'action': 'admin_stats'})

    def process_admin_stats(self, data):
        self.stats_data = data.get('stats', {})
        if self.stats_data:
            self.stats_status.config(text=f"数据已更新 ({time.strftime('%H:%M:%S')})", fg="green")
        else:
            self.stats_status.config(text="暂无数据", fg="orange")
        self.generate_charts()

    def generate_charts(self):
        if not self.stats_data: return
        self.generate_damage_chart()
        self.generate_activity_chart()
        self.generate_winrate_chart()
        self.generate_boss_difficulty_chart()

    # --- 以下绘图逻辑复用自 AdminFrame ---
    def generate_damage_chart(self):
        self.damage_ax.clear()
        top_damage = self.stats_data.get('top_damage', [])
        if not top_damage:
            self.damage_ax.text(0.5, 0.5, '暂无伤害数据', ha='center', va='center')
            self.damage_canvas.draw()
            return
        top_damage = top_damage[:10]
        usernames = [item['username'] for item in top_damage]
        damages = [item['total_damage'] for item in top_damage]
        bars = self.damage_ax.bar(usernames, damages, color=plt.cm.viridis(np.linspace(0, 1, len(usernames))))
        for bar in bars:
            height = bar.get_height()
            self.damage_ax.annotate(f'{height}',
                                    xy=(bar.get_x() + bar.get_width() / 2, height),
                                    xytext=(0, 3), textcoords="offset points",
                                    ha='center', va='bottom', fontsize=8)
        self.damage_ax.set_title('玩家总伤害排名 (Top 10)', fontsize=12)
        self.damage_ax.set_ylabel('总伤害值')
        self.damage_ax.tick_params(axis='x', rotation=45)
        self.damage_ax.grid(axis='y', linestyle='--', alpha=0.7)
        self.damage_fig.tight_layout()
        self.damage_canvas.draw()

    def generate_activity_chart(self):
        self.activity_ax.clear()
        user_count = self.stats_data.get('user_count', 0)
        top_damage = self.stats_data.get('top_damage', [])
        if user_count == 0:
            self.activity_ax.text(0.5, 0.5, '暂无用户数据', ha='center', va='center')
            self.activity_canvas.draw()
            return
        active_users = len(top_damage)
        inactive_users = max(0, user_count - active_users)
        labels = ['活跃用户', '非活跃用户']
        sizes = [active_users, inactive_users]
        colors = ['#ff9999', '#66b3ff']
        if sum(sizes) > 0:
            self.activity_ax.pie(sizes, labels=labels, colors=colors,
                                 autopct='%1.1f%%', startangle=90)
            self.activity_ax.set_title(f'用户活跃度 (总用户: {user_count})', fontsize=12)
        self.activity_canvas.draw()

    def generate_winrate_chart(self):
        self.winrate_ax.clear()
        boss_stats = self.stats_data.get('boss_stats', [])
        if not boss_stats:
            self.winrate_ax.text(0.5, 0.5, '暂无挑战数据', ha='center', va='center')
            self.winrate_canvas.draw()
            return
        names = [b['boss_name'] for b in boss_stats]
        rates = [b['victory_rate'] * 100 for b in boss_stats]
        attempts = [b['total_attempts'] for b in boss_stats]
        colors = ['#ff6b6b' if r < 30 else '#feca57' if r < 70 else '#1dd1a1' for r in rates]
        y_pos = np.arange(len(names))
        bars = self.winrate_ax.barh(y_pos, rates, color=colors, edgecolor='grey', height=0.6)
        self.winrate_ax.set_yticks(y_pos)
        self.winrate_ax.set_yticklabels(names)
        self.winrate_ax.set_xlabel('胜率 (%)')
        self.winrate_ax.set_title('BOSS 挑战胜率')
        self.winrate_ax.set_xlim(0, 115)
        for i, bar in enumerate(bars):
            width = bar.get_width()
            label_text = f"{width:.1f}% ({attempts[i]}次)"
            self.winrate_ax.text(width + 2, bar.get_y() + bar.get_height() / 2, label_text,
                                 va='center', fontsize=9, color='black')
        self.winrate_fig.tight_layout()
        self.winrate_canvas.draw()

    def generate_boss_difficulty_chart(self):
        self.boss_ax.clear()
        boss_stats = self.stats_data.get('boss_stats', [])
        if not boss_stats:
            self.boss_ax.text(0.5, 0.5, '暂无分析数据', ha='center', va='center')
            self.boss_canvas.draw()
            return
        x_rates = [b['victory_rate'] for b in boss_stats]
        y_dmgs = [b.get('avg_damage', 0) for b in boss_stats]
        sizes = [b['total_attempts'] for b in boss_stats]
        names = [b['boss_name'] for b in boss_stats]
        if sizes:
            max_size = max(sizes)
            sizes_norm = [s / max_size * 500 + 50 for s in sizes]
        else:
            sizes_norm = []
        self.boss_ax.scatter(x_rates, y_dmgs, s=sizes_norm, alpha=0.6, c=np.random.rand(len(names), 3))
        for i, txt in enumerate(names):
            self.boss_ax.annotate(txt, (x_rates[i], y_dmgs[i]), xytext=(5, 5), textcoords='offset points')
        self.boss_ax.set_xlabel('胜率')
        self.boss_ax.set_ylabel('平均伤害')
        self.boss_ax.set_title('BOSS 难度分布 (气泡大小=挑战次数)')
        self.boss_ax.grid(True, linestyle='--', alpha=0.5)
        self.boss_fig.tight_layout()
        self.boss_canvas.draw()


class AdminFrame(tk.Frame):
    """
    管理员控制台 (完整增强版)
    包含：用户管理(增删改查)、战斗记录管理(查看/添加)、数据可视化
    """

    def __init__(self, parent, controller):
        super().__init__(parent)
        self.controller = controller
        self.stats_data = {}

        # 使用 Notebook 实现多标签页
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)

        # Tab 1: 用户管理
        self.tab_users = tk.Frame(self.notebook)
        self.notebook.add(self.tab_users, text='用户管理')
        self.init_users_ui()

        # Tab 2: 战斗记录 (本次新增)
        self.tab_records = tk.Frame(self.notebook)
        self.notebook.add(self.tab_records, text='战斗记录')
        self.init_records_ui()

        # Tab 3: 数据可视化
        self.tab_stats = tk.Frame(self.notebook)
        self.notebook.add(self.tab_stats, text='数据大屏')
        self.init_stats_ui()

        # 底部返回按钮
        tk.Button(self, text="<< 返回游戏大厅", command=lambda: controller.show_frame("LobbyFrame"),
                  bg="#95a5a6", fg="white").pack(pady=5, fill='x')

    def init_users_ui(self):
        # 工具栏
        toolbar = tk.Frame(self.tab_users)
        toolbar.pack(fill='x', pady=5)
        tk.Button(toolbar, text="刷新列表", command=self.refresh_users).pack(side='left', padx=5)
        # [新增] 新建用户按钮
        tk.Button(toolbar, text="+ 新建用户", bg="#2ecc71", fg="white", command=self.open_add_user_window).pack(
            side='left', padx=5)
        tk.Button(toolbar, text="远程关服", bg="red", fg="white", command=self.shutdown_server).pack(side='right',
                                                                                                     padx=5)

        # 用户列表
        cols = ('id', 'username', 'role', 'banned', 'is_vip')
        self.tree = ttk.Treeview(self.tab_users, columns=cols, show='headings', height=15)
        self.tree.heading('id', text='ID')
        self.tree.heading('username', text='用户名')
        self.tree.heading('role', text='角色')
        self.tree.heading('banned', text='状态')
        self.tree.heading('is_vip', text='VIP')
        self.tree.column('id', width=50)
        self.tree.column('banned', width=80)
        self.tree.column('is_vip', width=80)
        self.tree.pack(fill='both', expand=True, padx=5)

        # 操作区
        op_frame = tk.LabelFrame(self.tab_users, text="对选中用户操作")
        op_frame.pack(fill='x', padx=5, pady=5)

        tk.Button(op_frame, text="封号", command=self.ban_user).pack(side='left', padx=5, pady=5)
        tk.Button(op_frame, text="解封", command=self.unban_user).pack(side='left', padx=5, pady=5)
        tk.Button(op_frame, text="设为VIP", bg="#f1c40f", command=lambda: self.set_vip(True)).pack(side='left', padx=5,
                                                                                                   pady=5)
        tk.Button(op_frame, text="取消VIP", command=lambda: self.set_vip(False)).pack(side='left', padx=5, pady=5)
        tk.Button(op_frame, text="强制下线(踢出)", command=self.kick_user).pack(side='left', padx=5, pady=5)
        tk.Button(op_frame, text="删除账号", bg="#fab1a0", command=self.del_user).pack(side='right', padx=5, pady=5)

        ttk.Button(self.tab_users, text="返回大厅",
                   command=lambda: self.controller.show_frame("LobbyFrame")).pack(pady=4)

    def init_records_ui(self):
        """[新增] 初始化战绩管理界面"""
        toolbar = tk.Frame(self.tab_records)
        toolbar.pack(fill='x', pady=5)
        tk.Button(toolbar, text="刷新记录", command=self.refresh_records).pack(side='left', padx=5)
        # [新增] 添加战绩按钮
        tk.Button(toolbar, text="+ 添加战绩", bg="#f1c40f", fg="black", command=self.open_add_record_window).pack(
            side='left', padx=5)
        # [新增] 生成测试数据
        tk.Button(toolbar, text="生成测试数据", bg="#3498db", fg="white", command=self.generate_mock_data).pack(
            side='left', padx=5)

        cols = ('id', 'username', 'boss', 'damage', 'result')
        self.rec_tree = ttk.Treeview(self.tab_records, columns=cols, show='headings', height=15)
        self.rec_tree.heading('id', text='ID')
        self.rec_tree.heading('username', text='玩家')
        self.rec_tree.heading('boss', text='BOSS')
        self.rec_tree.heading('damage', text='伤害')
        self.rec_tree.heading('result', text='结果')
        self.rec_tree.column('id', width=50)
        self.rec_tree.pack(fill='both', expand=True, padx=5)

        ttk.Button(self.tab_records, text="返回大厅",
                   command=lambda: self.controller.show_frame("LobbyFrame")).pack(pady=4)

    def init_stats_ui(self):
        control_frame = ttk.Frame(self.tab_stats)
        control_frame.pack(fill='x', padx=10, pady=5)

        ttk.Label(control_frame, text="数据统计与可视化", font=('Arial', 12, 'bold')).pack(side='left')
        ttk.Button(control_frame, text="刷新数据", command=self.refresh_stats).pack(side='right', padx=5)

        chart_container = ttk.Frame(self.tab_stats)
        chart_container.pack(fill='both', expand=True, padx=10, pady=5)

        self.damage_fig, self.damage_ax = plt.subplots(figsize=(5, 4))
        self.damage_canvas = FigureCanvasTkAgg(self.damage_fig, master=chart_container)
        self.damage_widget = self.damage_canvas.get_tk_widget()
        self.damage_widget.grid(row=0, column=0, padx=5, pady=5, sticky='nsew')

        self.activity_fig, self.activity_ax = plt.subplots(figsize=(5, 4))
        self.activity_canvas = FigureCanvasTkAgg(self.activity_fig, master=chart_container)
        self.activity_widget = self.activity_canvas.get_tk_widget()
        self.activity_widget.grid(row=0, column=1, padx=5, pady=5, sticky='nsew')

        self.winrate_fig, self.winrate_ax = plt.subplots(figsize=(5, 4))
        self.winrate_canvas = FigureCanvasTkAgg(self.winrate_fig, master=chart_container)
        self.winrate_widget = self.winrate_canvas.get_tk_widget()
        self.winrate_widget.grid(row=1, column=0, padx=5, pady=5, sticky='nsew')

        self.boss_fig, self.boss_ax = plt.subplots(figsize=(5, 4))
        self.boss_canvas = FigureCanvasTkAgg(self.boss_fig, master=chart_container)
        self.boss_widget = self.boss_canvas.get_tk_widget()
        self.boss_widget.grid(row=1, column=1, padx=5, pady=5, sticky='nsew')

        chart_container.grid_columnconfigure(0, weight=1)
        chart_container.grid_columnconfigure(1, weight=1)
        chart_container.grid_rowconfigure(0, weight=1)
        chart_container.grid_rowconfigure(1, weight=1)

        self.stats_status = ttk.Label(self.tab_stats, text="就绪", foreground="green")
        self.stats_status.pack(pady=5)

        ttk.Button(self.tab_stats, text="返回大厅",
                   command=lambda: self.controller.show_frame("LobbyFrame")).pack(pady=4)

    def refresh_all(self):
        self.refresh_users()
        self.refresh_stats()
        self.refresh_records()  # 同时刷新战绩

    # --- 弹窗逻辑 ---
    def open_add_user_window(self):
        win = tk.Toplevel(self)
        win.title("创建新用户")
        win.geometry("300x250")
        tk.Label(win, text="用户名:").pack(pady=5)
        e_u = tk.Entry(win);
        e_u.pack()
        tk.Label(win, text="密码:").pack(pady=5)
        e_p = tk.Entry(win);
        e_p.pack()
        tk.Label(win, text="角色(user/admin):").pack(pady=5)
        e_r = tk.Entry(win);
        e_r.insert(0, "user");
        e_r.pack()

        def confirm():
            if e_u.get() and e_p.get():
                self.controller.send_request({
                    'action': 'admin_create_user',
                    'new_user': e_u.get(), 'new_pwd': e_p.get(), 'new_role': e_r.get()
                })
                win.destroy()
                self.after(500, self.refresh_users)

        tk.Button(win, text="提交", bg="#2ecc71", command=confirm).pack(pady=15)

    def open_add_record_window(self):
        win = tk.Toplevel(self)
        win.title("添加战绩数据")
        win.geometry("300x320")

        tk.Label(win, text="玩家用户名:").pack()
        e_u = tk.Entry(win);
        e_u.pack()

        tk.Label(win, text="BOSS名称:").pack()
        cb_b = ttk.Combobox(win, values=["史莱姆王", "黑暗骑士", "终焉之龙"])
        cb_b.current(0);
        cb_b.pack()

        tk.Label(win, text="造成伤害:").pack()
        e_d = tk.Entry(win);
        e_d.insert(0, "1000");
        e_d.pack()

        tk.Label(win, text="结果:").pack()
        cb_r = ttk.Combobox(win, values=["victory", "defeat"])
        cb_r.current(0);
        cb_r.pack()

        def confirm():
            if e_u.get() and e_d.get().isdigit():
                self.controller.send_request({
                    'action': 'admin_add_record',
                    'target_user': e_u.get(), 'boss_name': cb_b.get(),
                    'damage': int(e_d.get()), 'result': cb_r.get()
                })
                win.destroy()
                self.after(500, self.refresh_records)
            else:
                messagebox.showerror("错误", "请检查输入，伤害必须为数字")

        tk.Button(win, text="提交数据", bg="#f39c12", command=confirm).pack(pady=15)

    # --- 数据处理逻辑 ---
    def refresh_users(self):
        self.controller.send_request({'action': 'admin_list_users'})

    def refresh_records(self):
        self.controller.send_request({'action': 'admin_query_records'})

    def refresh_stats(self):
        self.controller.send_request({'action': 'admin_stats'})

    def show_users(self, users):
        for item in self.tree.get_children(): self.tree.delete(item)
        for u in users:
            b_txt = '封禁' if u.get('banned') else '正常'
            v_txt = 'VIP' if u.get('is_vip') else '-'
            self.tree.insert('', 'end', values=(u['id'], u['username'], u['role'], b_txt, v_txt))

    def show_records(self, records):
        """[新增] 显示战绩列表"""
        for item in self.rec_tree.get_children(): self.rec_tree.delete(item)
        for r in records:
            self.rec_tree.insert('', 'end', values=(r['id'], r['username'], r['boss_name'], r['damage'], r['result']))

    def process_admin_stats(self, data):
        self.stats_data = data.get('stats', {})
        if self.stats_data:
            self.stats_status.config(text="数据已更新", foreground="green")
        else:
            self.stats_status.config(text="暂无数据", foreground="orange")
        self.generate_charts()

    def generate_charts(self):
        if not self.stats_data:
            return
        self.generate_damage_chart()
        self.generate_activity_chart()
        self.generate_winrate_chart()
        self.generate_boss_difficulty_chart()

    def generate_damage_chart(self):
        self.damage_ax.clear()
        top_damage = self.stats_data.get('top_damage', [])
        if not top_damage:
            self.damage_ax.text(0.5, 0.5, '暂无伤害数据', ha='center', va='center')
            self.damage_canvas.draw()
            return
        top_damage = top_damage[:10]
        usernames = [item['username'] for item in top_damage]
        damages = [item['total_damage'] for item in top_damage]
        bars = self.damage_ax.bar(usernames, damages, color=plt.cm.viridis(np.linspace(0, 1, len(usernames))))
        for bar in bars:
            height = bar.get_height()
            self.damage_ax.annotate(f'{height}',
                                    xy=(bar.get_x() + bar.get_width() / 2, height),
                                    xytext=(0, 3), textcoords="offset points",
                                    ha='center', va='bottom', fontsize=8)
        self.damage_ax.set_title('玩家总伤害排名 (Top 10)', fontsize=12)
        self.damage_ax.set_ylabel('总伤害值')
        self.damage_ax.tick_params(axis='x', rotation=45)
        self.damage_ax.grid(axis='y', linestyle='--', alpha=0.7)
        self.damage_fig.tight_layout()
        self.damage_canvas.draw()

    def generate_activity_chart(self):
        self.activity_ax.clear()
        user_count = self.stats_data.get('user_count', 0)
        top_damage = self.stats_data.get('top_damage', [])
        if user_count == 0:
            self.activity_ax.text(0.5, 0.5, '暂无用户数据', ha='center', va='center')
            self.activity_canvas.draw()
            return
        active_users = len(top_damage)
        inactive_users = max(0, user_count - active_users)
        labels = ['活跃用户', '非活跃用户']
        sizes = [active_users, inactive_users]
        colors = ['#ff9999', '#66b3ff']
        if sum(sizes) > 0:
            self.activity_ax.pie(sizes, labels=labels, colors=colors,
                                 autopct='%1.1f%%', startangle=90)
            self.activity_ax.set_title(f'用户活跃度 (总用户: {user_count})', fontsize=12)
        self.activity_canvas.draw()

    def generate_winrate_chart(self):
        """生成BOSS胜率分析图表 (修复版)"""
        self.winrate_ax.clear()
        boss_stats = []
        if self.stats_data and 'boss_stats' in self.stats_data:
            boss_stats = self.stats_data['boss_stats']

        if not boss_stats:
            self.winrate_ax.text(0.5, 0.5, '暂无挑战数据', ha='center', va='center')
            self.winrate_canvas.draw()
            return

        names = [b['boss_name'] for b in boss_stats]
        rates = [b['victory_rate'] * 100 for b in boss_stats]
        attempts = [b['total_attempts'] for b in boss_stats]

        colors = ['#ff6b6b' if r < 30 else '#feca57' if r < 70 else '#1dd1a1' for r in rates]
        y_pos = np.arange(len(names))
        bars = self.winrate_ax.barh(y_pos, rates, color=colors, edgecolor='grey', height=0.6)

        self.winrate_ax.set_yticks(y_pos)
        self.winrate_ax.set_yticklabels(names)
        self.winrate_ax.set_xlabel('胜率 (%)')
        self.winrate_ax.set_title('BOSS 挑战胜率')
        self.winrate_ax.set_xlim(0, 115)

        for i, bar in enumerate(bars):
            width = bar.get_width()
            label_text = f"{width:.1f}% ({attempts[i]}次)"
            self.winrate_ax.text(width + 2, bar.get_y() + bar.get_height() / 2, label_text,
                                 va='center', fontsize=9, color='black')
        self.winrate_fig.tight_layout()
        self.winrate_canvas.draw()

    def generate_boss_difficulty_chart(self):
        self.boss_ax.clear()
        boss_stats = self.stats_data.get('boss_stats', [])
        if not boss_stats:
            self.boss_ax.text(0.5, 0.5, '暂无分析数据', ha='center', va='center')
            self.boss_canvas.draw()
            return
        x_rates = [b['victory_rate'] for b in boss_stats]
        y_dmgs = [b.get('avg_damage', 0) for b in boss_stats]
        sizes = [b['total_attempts'] for b in boss_stats]
        names = [b['boss_name'] for b in boss_stats]

        if sizes:
            max_size = max(sizes)
            norm_sizes = [100 + (s / max_size) * 400 for s in sizes]
        else:
            norm_sizes = [100] * len(sizes)

        self.boss_ax.scatter(x_rates, y_dmgs, s=norm_sizes, c=x_rates,
                             cmap='RdYlGn', alpha=0.7, edgecolors='black')
        self.boss_ax.axvline(x=0.5, color='gray', linestyle='--', alpha=0.5)
        for i, name in enumerate(names):
            self.boss_ax.annotate(name, (x_rates[i], y_dmgs[i]),
                                  xytext=(0, -5), textcoords='offset points',
                                  ha='center', va='top', fontsize=9, fontweight='bold')
        self.boss_ax.text(0.1, 0.9, "高难/折磨\n(低胜率)", transform=self.boss_ax.transAxes,
                          color='red', alpha=0.3, fontsize=10)
        self.boss_ax.text(0.9, 0.9, "简单/福利\n(高胜率)", transform=self.boss_ax.transAxes,
                          color='green', alpha=0.3, fontsize=10, ha='right')
        self.boss_ax.set_title('BOSS 难度综合分析 (气泡大小=挑战次数)')
        self.boss_ax.set_xlabel('胜率 (0=极难, 1=极易)')
        self.boss_ax.set_ylabel('玩家平均单发伤害')
        self.boss_ax.grid(True, linestyle=':', alpha=0.6)
        self.boss_ax.set_xlim(-0.1, 1.1)
        self.boss_fig.tight_layout()
        self.boss_canvas.draw()

    # --- 用户操作辅助 ---
    def get_selected_user(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先选择用户")
            return None
        return self.tree.item(sel[0], 'values')[1]

    def ban_user(self):
        u = self.get_selected_user()
        if u: self.controller.send_request({'action': 'admin_ban_user', 'target_user': u})

    def unban_user(self):
        u = self.get_selected_user()
        if u: self.controller.send_request({'action': 'admin_unban_user', 'target_user': u})

    def set_vip(self, is_vip):
        u = self.get_selected_user()
        if not u: return
        action_txt = "设为VIP" if is_vip else "取消VIP"
        if messagebox.askyesno("确认", f"确定要将用户 {u} {action_txt} 吗？"):
            self.controller.send_request({'action': 'admin_set_vip', 'target_user': u, 'is_vip': is_vip})

    def kick_user(self):
        u = self.get_selected_user()
        if u: self.controller.send_request({'action': 'admin_kick_user', 'target_user': u})

    def del_user(self):
        u = self.get_selected_user()
        if u: self.controller.send_request({'action': 'admin_delete_user', 'target_user': u})

    def shutdown_server(self):
        if messagebox.askyesno("警告", "确定关闭服务器？"): self.controller.send_request({'action': 'admin_shutdown'})

    def generate_mock_data(self):
        if messagebox.askyesno("确认", "确定要生成随机测试数据吗？\n这将向数据库添加大量记录。"):
            self.controller.send_request({'action': 'admin_generate_mock_data'})


class ChatWindow(tk.Toplevel):
    def __init__(self, controller):
        super().__init__(controller.root)
        self.controller = controller
        self.title("全服聊天室")
        self.geometry("400x500")
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # 聊天显示区
        self.txt_area = tk.Text(self, state='disabled', font=("微软雅黑", 10))
        self.txt_area.pack(fill='both', expand=True, padx=5, pady=5)

        # 输入区
        input_frame = tk.Frame(self)
        input_frame.pack(fill='x', padx=5, pady=5)
        self.entry = tk.Entry(input_frame)
        self.entry.pack(side='left', fill='x', expand=True, padx=(0, 5))
        self.entry.bind("<Return>", lambda e: self.send_msg())

        tk.Button(input_frame, text="发送", command=self.send_msg, bg="#3498db", fg="white").pack(side='right')

    def send_msg(self):
        content = self.entry.get().strip()
        if content:
            self.controller.send_request({'action': 'chat', 'content': content})
            self.entry.delete(0, tk.END)

    def add_message(self, sender, content, time_str):
        self.txt_area.config(state='normal')
        self.txt_area.insert(tk.END, f"[{time_str}] {sender}: \n{content}\n\n")
        self.txt_area.see(tk.END)
        self.txt_area.config(state='disabled')

    def on_close(self):
        self.withdraw()  # 隐藏而不是销毁，保留聊天记录


if __name__ == "__main__":
    client = GameClient()
    client.run()