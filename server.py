# -*- coding: utf-8 -*-
import socket
import threading
import json
import sqlite3
import time
import random
import urllib.request
import re
from game_config import *


def get_daily_luck_bonus():
    """爬取每日幸运数字并计算暴击率加成"""
    url = "https://www.ttnongli.com/jinri/luckynum_2025-10-29.html"
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as response:
            html = response.read().decode('utf-8')
            # 匹配 "幸运数字是5、10" 或 "幸运数字是5和10"
            match = re.search(r'幸运数字是(\d+)[、和](\d+)', html)
            if match:
                n1 = int(match.group(1))
                n2 = int(match.group(2))
                # 规则: (num1 + num2) * 0.01
                bonus = (n1 + n2) * 0.01
                print(f"✨ [每日运势] 今日幸运数字: {n1}, {n2} -> 全员暴击率加成: +{int(bonus * 100)}%")
                return bonus
    except Exception as e:
        print(f"⚠️ [每日运势] 获取失败: {e}")
    return 0.0


class DatabaseManager:
    def __init__(self):
        self.conn = sqlite3.connect(DB_NAME, check_same_thread=False)
        self.init_tables()
        self.init_admin()

    def get_cursor(self):
        return self.conn.cursor()

    def ban_user(self, username):
        cursor = self.get_cursor()
        try:
            cursor.execute("UPDATE users SET banned=1 WHERE username=?", (username,))
            self.conn.commit()
            return True
        except:
            return False
        finally:
            cursor.close()

    def unban_user(self, username):
        cursor = self.get_cursor()
        try:
            cursor.execute("UPDATE users SET banned=0 WHERE username=?", (username,))
            self.conn.commit()
            return True
        except:
            return False
        finally:
            cursor.close()

    def set_vip_status(self, username, is_vip):
        cursor = self.get_cursor()
        try:
            val = 1 if is_vip else 0
            cursor.execute("UPDATE users SET is_vip=? WHERE username=?", (val, username))
            self.conn.commit()
            return True
        except:
            return False
        finally:
            cursor.close()

    # [新增] 高级统计查询 (用于画图)
    def get_boss_challenge_stats(self):
        cursor = self.get_cursor()
        try:
            # 1. 获取所有已知的BOSS名称 (从配置 + 数据库)
            config_bosses = [b['name'] for b in BOSS_LEVELS]

            cursor.execute("SELECT DISTINCT boss_name FROM records WHERE boss_name IS NOT NULL")
            db_bosses = [row[0] for row in cursor.fetchall()]

            # 合并去重
            all_bosses = list(set(config_bosses + db_bosses))

            if not all_bosses: return []

            results = []
            for boss_name in all_bosses:
                # 统计总场次和胜场
                cursor.execute("""
                               SELECT COUNT(*), SUM(CASE WHEN result = 'victory' THEN 1 ELSE 0 END)
                               FROM records
                               WHERE boss_name = ?
                                 AND result IN ('victory', 'defeat')
                               """, (boss_name,))
                row = cursor.fetchone()
                total = row[0] or 0
                wins = row[1] or 0

                # 统计平均伤害
                cursor.execute("SELECT AVG(damage) FROM records WHERE boss_name = ? AND damage > 0", (boss_name,))
                avg_dmg = cursor.fetchone()[0] or 0

                # 即使没有记录，也显示该BOSS（数据为0）
                results.append({
                    'boss_name': boss_name, 'total_attempts': total,
                    'victory_rate': (wins / total) if total > 0 else 0.0,
                    'avg_damage': round(avg_dmg, 1)
                })

            # 按BOSS名称排序，保证图表顺序一致
            # 优先按配置顺序排序
            def sort_key(b_name):
                try:
                    return config_bosses.index(b_name)
                except ValueError:
                    return 999  # 未知BOSS排最后

            results.sort(key=lambda x: sort_key(x['boss_name']))
            return results
        finally:
            cursor.close()

    # [新增] 活跃度统计
    def get_user_activity_stats(self):
        cursor = self.get_cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM users")
            total = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(DISTINCT username) FROM records")  # 简化版活跃判定
            active = cursor.fetchone()[0]
            return {'total_users': total, 'active_users': active, 'inactive_users': max(0, total - active)}
        finally:
            cursor.close()

    # [新增] 通用查询
    def query_records(self, filters=None):
        cursor = self.get_cursor()
        try:
            sql = "SELECT id, username, boss_name, damage, result FROM records"
            # 这里为了简化，暂不实现复杂 filters 拼接，直接查全部或按需扩展
            if filters: pass
            cursor.execute(sql + " ORDER BY id DESC LIMIT 100")
            return [{'id': r[0], 'username': r[1], 'boss_name': r[2], 'damage': r[3], 'result': r[4]} for r in
                    cursor.fetchall()]
        finally:
            cursor.close()

    def init_tables(self):
        cursor = self.get_cursor()
        try:
            cursor.execute('''CREATE TABLE IF NOT EXISTS users
                              (
                                  id
                                  INTEGER
                                  PRIMARY
                                  KEY
                                  AUTOINCREMENT,
                                  username
                                  TEXT
                                  UNIQUE,
                                  password
                                  TEXT,
                                  role
                                  TEXT
                                  DEFAULT
                                  'user',
                                  banned
                                  INTEGER
                                  DEFAULT
                                  0,
                                  is_vip
                                  INTEGER
                                  DEFAULT
                                  0
                              )''')
            cursor.execute('''CREATE TABLE IF NOT EXISTS records
                              (
                                  id
                                  INTEGER
                                  PRIMARY
                                  KEY
                                  AUTOINCREMENT,
                                  username
                                  TEXT,
                                  boss_name
                                  TEXT,
                                  damage
                                  INTEGER,
                                  result
                                  TEXT
                              )''')
            self.conn.commit()

            # [新增] 检查并添加 banned 字段
            try:
                cursor.execute("SELECT banned FROM users LIMIT 1")
            except Exception:
                try:
                    cursor.execute("ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0")
                    self.conn.commit()
                    print('已为 users 表添加 banned 字段')
                except Exception as e:
                    print(f'添加 banned 字段失败: {e}')

            # [新增] 检查并添加 is_vip 字段
            try:
                cursor.execute("SELECT is_vip FROM users LIMIT 1")
            except Exception:
                try:
                    cursor.execute("ALTER TABLE users ADD COLUMN is_vip INTEGER DEFAULT 0")
                    self.conn.commit()
                    print('已为 users 表添加 is_vip 字段')
                except Exception as e:
                    print(f'添加 is_vip 字段失败: {e}')
        finally:
            cursor.close()

    def init_admin(self):
        cursor = self.get_cursor()
        try:
            cursor.execute("SELECT 1 FROM users WHERE username='admin'")
            if not cursor.fetchone():
                cursor.execute("INSERT INTO users (username, password, role, is_vip) VALUES (?, ?, ?, ?)",
                               ('admin', '123456', 'admin', 1))
                self.conn.commit()
                print("已初始化默认管理员账号: admin / 123456")
        except Exception as e:
            print(f"初始化管理员失败: {e}")
        finally:
            cursor.close()

    def login(self, username, password):
        cursor = self.get_cursor()
        try:
            cursor.execute("SELECT role, banned FROM users WHERE username=? AND password=?", (username, password))
            return cursor.fetchone()
        finally:
            cursor.close()

    def register(self, username, password, role='user'):
        cursor = self.get_cursor()
        try:
            cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                           (username, password, role))
            self.conn.commit()
            return True, "注册成功"
        except sqlite3.IntegrityError:
            return False, "用户名已存在"
        finally:
            cursor.close()

    # [新增] 修改个人信息
    def update_profile(self, username, old_pwd, new_username, new_pwd):
        cursor = self.get_cursor()
        try:
            # 1. 验证旧密码
            cursor.execute("SELECT id FROM users WHERE username=? AND password=?", (username, old_pwd))
            row = cursor.fetchone()
            if not row:
                return False, "旧密码错误"

            user_id = row[0]

            # 2. 如果修改用户名，检查重复
            if new_username and new_username != username:
                cursor.execute("SELECT 1 FROM users WHERE username=?", (new_username,))
                if cursor.fetchone():
                    return False, "新用户名已存在"
                cursor.execute("UPDATE users SET username=? WHERE id=?", (new_username, user_id))
                # 同时更新战绩表中的用户名（如果有外键关联最好，这里手动更新）
                cursor.execute("UPDATE records SET username=? WHERE username=?", (new_username, username))

            # 3. 修改密码
            if new_pwd:
                cursor.execute("UPDATE users SET password=? WHERE id=?", (new_pwd, user_id))

            self.conn.commit()
            return True, "修改成功，请重新登录"
        except Exception as e:
            return False, f"修改失败: {e}"
        finally:
            cursor.close()

    def add_record(self, username, boss_name, damage, result):
        cursor = self.get_cursor()
        try:
            cursor.execute("INSERT INTO records (username, boss_name, damage, result) VALUES (?, ?, ?, ?)",
                           (username, boss_name, damage, result))
            self.conn.commit()
        finally:
            cursor.close()

    def generate_mock_data(self):
        cursor = self.get_cursor()
        try:
            # 模拟用户
            mock_users = [f"player{i}" for i in range(1, 6)]
            for u in mock_users:
                try:
                    cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (u, '123', 'user'))
                except:
                    pass

            # 模拟战绩
            bosses = ["史莱姆王", "黑暗骑士", "终焉之龙"]
            results = ["victory", "defeat"]

            for _ in range(50):
                u = random.choice(mock_users + ['admin'])
                b = random.choice(bosses)
                r = random.choices(results, weights=[0.4, 0.6] if b == "终焉之龙" else [0.8, 0.2])[0]
                dmg = random.randint(500, 5000)
                cursor.execute("INSERT INTO records (username, boss_name, damage, result) VALUES (?, ?, ?, ?)",
                               (u, b, dmg, r))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Mock data error: {e}")
            return False
        finally:
            cursor.close()

    def delete_user(self, username):
        if username == 'admin': return False, "无法删除管理员"
        cursor = self.get_cursor()
        try:
            cursor.execute("DELETE FROM users WHERE username=?", (username,))
            cursor.execute("DELETE FROM records WHERE username=?", (username,))
            self.conn.commit()
            return True, "已删除"
        except:
            return False, "删除失败"
        finally:
            cursor.close()

    def list_users(self):
        cursor = self.get_cursor()
        try:
            cursor.execute("SELECT id, username, role, banned, is_vip FROM users")
            return [{'id': r[0], 'username': r[1], 'role': r[2], 'banned': bool(r[3]), 'is_vip': bool(r[4])} for r in
                    cursor.fetchall()]
        finally:
            cursor.close()

    def get_stats(self):
        cursor = self.get_cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM users")
            user_count = cursor.fetchone()[0]
            cursor.execute(
                "SELECT username, SUM(damage) as total FROM records GROUP BY username ORDER BY total DESC LIMIT 10")
            top_dmg = [{'username': r[0], 'total_damage': r[1]} for r in cursor.fetchall()]

            # [新增]
            return {
                'user_count': user_count,
                'top_damage': top_dmg,
                'boss_stats': self.get_boss_challenge_stats(),
                'activity_stats': self.get_user_activity_stats()
            }
        finally:
            cursor.close()


class GameServer:
    def __init__(self):
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.bind((HOST, PORT))
        self.server_socket.listen(5)
        self.db = DatabaseManager()

        self.clients = {}  # conn -> username
        self.clients_roles = {}  # conn -> role_code
        self.user_roles = {}  # username -> role (admin/user)
        self.user_vips = {}  # username -> bool (is_vip)
        self.logged_in_users = {}  # username -> conn

        self.rooms = {}
        self.user_room_map = {}
        self.room_id_counter = 1
        self.lock = threading.RLock()

        # 获取每日运势加成
        self.daily_crit_bonus = get_daily_luck_bonus()

        print(f"服务端已启动，监听 {HOST}:{PORT}...")

    def force_logout(self, username):
        """强制踢出用户"""
        with self.lock:
            conn = self.logged_in_users.get(username)
            if conn:
                try:
                    self.send_json(conn, {'type': 'server_force_logout', 'msg': '您已被管理员强制下线'})
                    conn.close()
                except:
                    pass
                if conn in self.clients: del self.clients[conn]
                if username in self.logged_in_users: del self.logged_in_users[username]
            self.cleanup_user_room(username)

    def broadcast_room(self, room_id, message_dict):
        with self.lock:
            if room_id not in self.rooms: return
            json_msg = json.dumps(message_dict) + "\n"
            players = self.rooms[room_id]['players'][:]
        for conn in players:
            try:
                conn.send(json_msg.encode('utf-8'))
            except:
                pass

    def send_json(self, conn, data):
        try:
            conn.send((json.dumps(data) + "\n").encode('utf-8'))
        except:
            pass

    def cleanup_user_room(self, username):
        if not username: return
        with self.lock:
            rid = self.user_room_map.get(username)
            if not rid:
                for r_id, room in self.rooms.items():
                    if username in room['usernames']:
                        rid = r_id
                        break

            if rid and rid in self.rooms:
                room = self.rooms[rid]
                if username in room['usernames']:
                    try:
                        idx = room['usernames'].index(username)
                        room['players'].pop(idx)
                        room['usernames'].pop(idx)
                        if len(room['roles']) > idx: room['roles'].pop(idx)

                        # 清理各项数据
                        for k in ['player_hp', 'player_max_hp', 'player_atk', 'player_crit', 'player_skill_mul',
                                  'player_shields',
                                  'player_next_skill']:
                            if k in room:
                                if isinstance(room[k], list) and len(room[k]) > idx:
                                    room[k].pop(idx)
                                elif isinstance(room[k], dict) and idx in room[k]:
                                    del room[k][idx]

                        self.broadcast_room(rid, {'type': 'info', 'msg': f'{username} 离开了房间'})

                        if len(room['players']) == 0:
                            del self.rooms[rid]
                            print(f"房间 {rid} 已销毁")
                    except Exception as e:
                        print(f"清理错误: {e}")

            if username in self.user_room_map:
                del self.user_room_map[username]

    def choose_action_by_prob(self, skills):
        codes = [a['code'] for a in skills]
        probs = [a.get('prob', 0) for a in skills]
        total = sum(probs)
        if total <= 0:
            probs = [1 / len(probs)] * len(probs)
        else:
            probs = [p / total for p in probs]
        chosen = random.choices(codes, weights=probs, k=1)[0]
        return next((a for a in skills if a['code'] == chosen), skills[0])

    def send_buffs_to_player(self, conn, room_id, idx):
        opts = random.sample(BUFF_POOL, k=min(3, len(BUFF_POOL)))
        self.send_json(conn, {'type': 'buff_options', 'options': opts})

    def process_round(self, room_id):
        with self.lock:
            room = self.rooms.get(room_id)
            if not room or room['state'] != 'playing': return

            players = room['players'][:]
            # 简单速度排序 (这里简单随机模拟速度波动)
            speed_list = [(conn, random.randint(1, 10)) for conn in players]
            speed_list.sort(key=lambda x: x[1], reverse=True)

            # 1. 玩家回合
            for entity, sp in speed_list:
                conn = entity
                if conn not in room['players']: continue
                idx = room['players'].index(conn)

                # [修复] 死亡玩家无法行动
                if room['player_hp'][idx] <= 0:
                    continue

                username = room['usernames'][idx]
                role_code = room['roles'][idx]
                skills = ROLE_SKILLS.get(role_code, [])

                # 获取玩家选择的技能
                chosen_skill = None
                if 'player_next_skill' in room and idx in room['player_next_skill']:
                    sc = room['player_next_skill'][idx]
                    chosen_skill = next((s for s in skills if s['code'] == sc), None)

                # 如果没有选择，或者蓝量不足，强制使用第一个技能（普攻，0蓝耗）
                if not chosen_skill:
                    chosen_skill = skills[0]

                cost = chosen_skill.get('cost', 0)
                if room['player_mp'][idx] < cost:
                    # 蓝量不足，强制普攻
                    chosen_skill = skills[0]
                    cost = chosen_skill.get('cost', 0)
                    self.broadcast_room(room_id, {'type': 'info',
                                                  'msg': f"{username} 蓝量不足，只能使用 {chosen_skill['name']}！"})

                # 扣除蓝量
                room['player_mp'][idx] -= cost
                skill = chosen_skill

                # 基础属性
                base_atk = room['player_atk'][idx]
                # 技能倍率加成
                smul = room['player_skill_mul'][idx]
                # 暴击率
                crit_rate = room['player_crit'][idx]

                # 计算技能效果
                power = skill.get('power', 0)
                heal_power = skill.get('heal', 0)

                # 1. 处理治疗 (独立判定)
                if heal_power > 0:
                    # 治疗逻辑
                    heal_amount = int(base_atk * heal_power)

                    # 治疗暴击判定
                    is_crit_heal = random.random() < crit_rate
                    if is_crit_heal:
                        heal_amount = int(heal_amount * 1.5)

                    old_hp = room['player_hp'][idx]
                    max_hp = room['player_max_hp'][idx]
                    new_hp = min(max_hp, old_hp + heal_amount)

                    room['player_hp'][idx] = new_hp
                    real_heal = new_hp - old_hp

                    # 广播治疗信息
                    crit_msg = " (暴击!)" if is_crit_heal else ""
                    self.broadcast_room(room_id, {
                        'type': 'info',
                        'msg': f"✨ {username} 使用 {skill['name']} 回复了 {real_heal} 点生命{crit_msg}"
                    })

                # 2. 处理伤害 (独立判定)
                if power > 0:
                    # 攻击逻辑
                    dmg = int(base_atk * power * smul)

                    # 伤害暴击判定
                    is_crit_dmg = random.random() < crit_rate
                    if is_crit_dmg:
                        dmg = int(dmg * 1.5)

                    room['boss_hp'] -= dmg
                    self.db.add_record(username, BOSS_LEVELS[room['boss_idx']]['name'], dmg, skill['name'])

                    crit_msg = " (暴击!)" if is_crit_dmg else ""
                    self.broadcast_room(room_id, {'type': 'update_battle', 'user': username, 'dmg': dmg,
                                                  'boss_hp': room['boss_hp'], 'is_crit': is_crit_dmg})

                    # 额外广播一条暴击信息，增强反馈
                    if is_crit_dmg:
                        self.broadcast_room(room_id,
                                            {'type': 'info', 'msg': f"💥 {username} 触发暴击！造成了 {dmg} 点伤害！"})

                # 3. 统一广播状态更新 (HP, MP, etc)
                self.broadcast_room(room_id, {
                    'type': 'player_update',
                    'user': username,
                    'hp': room['player_hp'][idx],
                    'max_hp': room['player_max_hp'][idx],
                    'mp': room['player_mp'][idx],
                    'max_mp': room['player_max_mp'][idx],
                    'atk': room['player_atk'][idx],
                    'crit': room['player_crit'][idx],
                    'skill_mul': room['player_skill_mul'][idx],
                    'shield': room['player_shields'][idx]
                })

                # 4. 检查BOSS死亡
                if room['boss_hp'] <= 0:
                    # [修复] 记录胜利数据
                    try:
                        defeated_boss = BOSS_LEVELS[room['boss_idx']]
                        boss_name = defeated_boss['name']
                        for uname in room.get('usernames', []):
                            self.db.add_record(uname, boss_name, 0, 'victory')
                    except Exception as e:
                        print(f"记录胜利数据失败: {e}")

                    room['boss_idx'] += 1
                    if room['boss_idx'] < len(BOSS_LEVELS):
                        nb = BOSS_LEVELS[room['boss_idx']]
                        room['boss_hp'] = nb['hp']
                        self.broadcast_room(room_id,
                                            {'type': 'new_boss', 'boss_name': nb['name'], 'boss_hp': nb['hp']})
                    else:
                        self.broadcast_room(room_id, {'type': 'game_over', 'msg': '恭喜通关！'})
                        room['state'] = 'waiting'
                        return

            # 2. BOSS 回合
            boss = BOSS_LEVELS[room['boss_idx']]
            bskills = BOSS_SKILLS.get(boss['id'], [])
            if bskills:
                bskill = self.choose_action_by_prob(bskills)
                dmg = int(boss['atk'] * bskill['power'])

                # 简单AOE
                for i in range(len(room['players'])):
                    incoming_dmg = dmg
                    # 护盾结算
                    if room['player_shields'][i] < 1.0:
                        incoming_dmg = int(incoming_dmg * room['player_shields'][i])
                        room['player_shields'][i] = 1.0  # 消耗护盾
                        # 可以选择广播一条消息说护盾生效了，这里简化处理

                    room['player_hp'][i] = max(0, room['player_hp'][i] - incoming_dmg)
                    # 每次扣血都要广播更新状态
                    self.broadcast_room(room_id, {
                        'type': 'player_update',
                        'user': room['usernames'][i],
                        'atk': room['player_atk'][i],
                        'crit': room['player_crit'][i],
                        'skill_mul': room['player_skill_mul'][i],
                        'hp': room['player_hp'][i],
                        'max_hp': room['player_max_hp'][i],
                        'shield': room['player_shields'][i]
                    })

                self.broadcast_room(room_id,
                                    {'type': 'info', 'msg': f"BOSS 使用 {bskill['name']} 造成了 {dmg} 点AOE伤害！"})

            # 3. 团灭判定
            if all(hp <= 0 for hp in room['player_hp']):
                # [修复] 记录失败数据
                try:
                    boss_name = BOSS_LEVELS[room['boss_idx']]['name']
                    for uname in room.get('usernames', []):
                        self.db.add_record(uname, boss_name, 0, 'defeat')
                except Exception as e:
                    print(f"记录失败数据失败: {e}")

                self.broadcast_room(room_id, {'type': 'game_over', 'msg': '全员阵亡！'})
                room['state'] = 'waiting'
                return

            # 回合结束清理
            room['ready_set'].clear()
            room['player_next_skill'] = {}

            # 回合结束回蓝
            for i in range(len(room['players'])):
                if room['player_hp'][i] > 0:
                    regen = int(room['player_max_mp'][i] * 0.1)
                    room['player_mp'][i] = min(room['player_max_mp'][i], room['player_mp'][i] + regen)
                    self.broadcast_room(room_id, {
                        'type': 'player_update',
                        'user': room['usernames'][i],
                        'hp': room['player_hp'][i],
                        'max_hp': room['player_max_hp'][i],
                        'mp': room['player_mp'][i],
                        'max_mp': room['player_max_mp'][i],
                        'atk': room['player_atk'][i],
                        'crit': room['player_crit'][i],
                        'skill_mul': room['player_skill_mul'][i],
                        'shield': room['player_shields'][i]
                    })

            self.broadcast_room(room_id, {'type': 'info', 'msg': '回合结束，请选择奖励并准备'})

            # 发送Buff选择
            for i, conn in enumerate(room['players']):
                if room['player_hp'][i] > 0: self.send_buffs_to_player(conn, room_id, i)

    def handle_client(self, conn, addr):
        current_user = None

        while True:
            try:
                data = conn.recv(BUF_SIZE)
                if not data: break
                msgs = data.decode('utf-8').split('\n')
                for msg_str in msgs:
                    if not msg_str: continue
                    try:
                        request = json.loads(msg_str)
                    except:
                        continue

                    cmd = request.get('action')

                    # === 基础功能 ===
                    if cmd == 'login':
                        username = request.get('username')
                        pwd = request.get('password')
                        with self.lock:
                            if username in self.logged_in_users:  # 顶号
                                try:
                                    self.logged_in_users[username].close()
                                except:
                                    pass
                                del self.logged_in_users[username]

                            role_data = self.db.login(username, pwd)
                            if role_data:
                                # role_data = (role, banned, is_vip)
                                role = role_data[0]
                                banned = bool(role_data[1]) if len(role_data) > 1 and role_data[1] else False
                                is_vip = bool(role_data[2]) if len(role_data) > 2 and role_data[2] else False
                                if banned:
                                    self.send_json(conn, {'status': 'fail', 'msg': '账号已被封禁，无法登录'})
                                else:
                                    current_user = username
                                    self.clients[conn] = current_user
                                    self.logged_in_users[username] = conn
                                    self.user_roles[username] = role
                                    self.user_vips[username] = is_vip
                                    self.send_json(conn, {'status': 'success', 'msg': '登录成功', 'role': role})
                            else:
                                self.send_json(conn, {'status': 'fail', 'msg': '账号或密码错误'})

                    elif cmd == 'register':
                        ok, msg = self.db.register(request['username'], request['password'])
                        self.send_json(conn, {'status': 'success' if ok else 'fail', 'msg': msg})

                    # === 房间与战斗 ===
                    elif cmd == 'select_role':
                        code = request.get('role')
                        with self.lock:
                            self.clients_roles[conn] = code
                            if current_user in self.user_room_map:
                                rid = self.user_room_map[current_user]
                                if rid in self.rooms:
                                    r = self.rooms[rid]
                                    if current_user in r['usernames']:
                                        idx = r['usernames'].index(current_user)
                                        r['roles'][idx] = code
                                        # 重置属性
                                        info = ROLES[code]
                                        r['player_hp'][idx] = info['hp']
                                        r['player_max_hp'][idx] = info['hp']
                                        r['player_mp'][idx] = info['mp']
                                        r['player_max_mp'][idx] = info['mp']
                                        r['player_atk'][idx] = info['atk']
                        self.send_json(conn, {'status': 'success', 'msg': f'已选择 {code}'})

                    elif cmd == 'create_room':
                        with self.lock:
                            rid = self.room_id_counter
                            self.room_id_counter += 1
                            role = self.clients_roles.get(conn, 'warrior')
                            info = ROLES[role]
                            self.rooms[rid] = {
                                'players': [conn], 'usernames': [current_user], 'roles': [role],
                                'player_hp': [info['hp']], 'player_max_hp': [info['hp']], 'player_atk': [info['atk']],
                                'player_mp': [info['mp']], 'player_max_mp': [info['mp']],
                                'player_crit': [info['crit_rate'] + self.daily_crit_bonus + (
                                    0.4 if self.user_vips.get(current_user, False) else 0)],
                                'player_shields': [1.0], 'player_skill_mul': [1.0],
                                'state': 'waiting', 'boss_idx': 0, 'boss_hp': 0, 'ready_set': set(),
                                'player_next_skill': {}
                            }
                            self.user_room_map[current_user] = rid
                            self.send_json(conn, {'status': 'success', 'room_id': rid, 'msg': '房间创建成功'})

                    elif cmd == 'join_room':
                        rid = int(request.get('room_id'))
                        with self.lock:
                            if rid in self.rooms:
                                r = self.rooms[rid]
                                if len(r['players']) < ROOM_CAPACITY and r['state'] == 'waiting':
                                    role = self.clients_roles.get(conn, 'warrior')
                                    info = ROLES[role]
                                    r['players'].append(conn)
                                    r['usernames'].append(current_user)
                                    r['roles'].append(role)
                                    r['player_hp'].append(info['hp'])
                                    r['player_max_hp'].append(info['hp'])
                                    r['player_mp'].append(info['mp'])
                                    r['player_max_mp'].append(info['mp'])
                                    r['player_atk'].append(info['atk'])
                                    r['player_crit'].append(info['crit_rate'] + self.daily_crit_bonus + (
                                        0.4 if self.user_vips.get(current_user, False) else 0))
                                    r['player_shields'].append(1.0)
                                    r['player_skill_mul'].append(1.0)
                                    self.user_room_map[current_user] = rid
                                    self.send_json(conn, {'status': 'success', 'room_id': rid, 'msg': '加入成功'})
                                    self.broadcast_room(rid, {'type': 'info', 'msg': f'{current_user} 加入房间'})
                                else:
                                    self.send_json(conn, {'status': 'fail', 'msg': '房间已满或正在游戏'})
                            else:
                                self.send_json(conn, {'status': 'fail', 'msg': '房间不存在'})

                    elif cmd == 'room_players':
                        rid = request.get('room_id')
                        with self.lock:
                            if rid in self.rooms:
                                names = self.rooms[rid]['usernames']
                                self.send_json(conn, {'type': 'room_players', 'players': names})

                    elif cmd == 'start_game':
                        if current_user in self.user_room_map:
                            rid = self.user_room_map[current_user]
                            with self.lock:
                                r = self.rooms[rid]
                                r['state'] = 'playing'
                                boss = BOSS_LEVELS[0]
                                r['boss_hp'] = boss['hp']
                                p_infos = []
                                for i in range(len(r['usernames'])):
                                    p_infos.append({
                                        'user': r['usernames'][i], 'role': r['roles'][i],
                                        'hp': r['player_hp'][i], 'max_hp': r['player_max_hp'][i],
                                        'mp': r['player_mp'][i], 'max_mp': r['player_max_mp'][i],
                                        'atk': r['player_atk'][i],
                                        'crit': r['player_crit'][i],
                                        'skill_mul': r['player_skill_mul'][i]
                                    })
                                self.broadcast_room(rid, {'type': 'game_start', 'boss_name': boss['name'],
                                                          'boss_hp': boss['hp'], 'boss_max_hp': boss['hp'],
                                                          'daily_bonus': self.daily_crit_bonus,
                                                          'players': p_infos})

                    elif cmd == 'ready':
                        if current_user in self.user_room_map:
                            rid = self.user_room_map[current_user]
                            with self.lock:
                                r = self.rooms[rid]
                                r['ready_set'].add(conn)
                                # 记录选择的技能
                                skill_code = request.get('skill_code')
                                if skill_code and conn in r['players']:
                                    idx = r['players'].index(conn)
                                    if 'player_next_skill' not in r: r['player_next_skill'] = {}
                                    r['player_next_skill'][idx] = skill_code

                                self.broadcast_room(rid, {'type': 'info', 'msg': f'{current_user} 已准备'})

                                # [修复] 检查是否所有存活玩家都已准备
                                all_alive_ready = True
                                has_alive_players = False
                                for i, p_conn in enumerate(r['players']):
                                    if r['player_hp'][i] > 0:  # 存活
                                        has_alive_players = True
                                        if p_conn not in r['ready_set']:
                                            all_alive_ready = False
                                            break

                                # 如果没有存活玩家(全灭)，通常会在 process_round 结尾处理，但防止卡死，这里也放行
                                if all_alive_ready and has_alive_players:
                                    self.process_round(rid)

                    elif cmd == 'choose_buff':
                        # [修复] 之前这里是 pass，导致 buff 无效
                        buff_code = request.get('buff_code')
                        if current_user in self.user_room_map:
                            rid = self.user_room_map[current_user]
                            with self.lock:
                                r = self.rooms[rid]
                                if conn in r['players']:
                                    idx = r['players'].index(conn)
                                    # 查找Buff
                                    buff = next((b for b in BUFF_POOL if b['code'] == buff_code), None)
                                    if buff:
                                        val = buff['value']
                                        msg_txt = ""
                                        if buff['type'] == 'atk_mul':
                                            r['player_atk'][idx] = int(r['player_atk'][idx] * val)
                                            msg_txt = f"攻击力提升！当前ATK: {r['player_atk'][idx]}"
                                        elif buff['type'] == 'heal':
                                            # [修复] 恢复为百分比回血逻辑
                                            if val > 1:
                                                new_hp = int(r['player_hp'][idx] * val)
                                                rec = new_hp - r['player_hp'][idx]
                                            else:
                                                rec = int(val)
                                                new_hp = r['player_hp'][idx] + rec

                                            r['player_hp'][idx] = min(r['player_max_hp'][idx], new_hp)
                                            msg_txt = f"生命回复 {rec}！"
                                        elif buff['type'] == 'max_hp':
                                            # [修复] 恢复为百分比提升上限逻辑
                                            old_max = r['player_max_hp'][idx]
                                            r['player_max_hp'][idx] = int(r['player_max_hp'][idx] * val)
                                            # 当前血量也按比例提升
                                            r['player_hp'][idx] = min(r['player_max_hp'][idx],
                                                                      int(r['player_hp'][idx] * val))
                                            inc = r['player_max_hp'][idx] - old_max
                                            msg_txt = f"生命上限提升 {inc}！"
                                        elif buff['type'] == 'shield':
                                            # 护盾：设置减伤倍率 (0.5 表示只受 50% 伤害)
                                            r['player_shields'][idx] = buff['value']
                                            msg_txt = f"获得护盾！下一次受击减伤 {int((1 - buff['value']) * 100)}%"
                                        elif buff['type'] == 'skill_mul':
                                            # 技能增强：叠加倍率
                                            r['player_skill_mul'][idx] = r['player_skill_mul'][idx] * buff['value']
                                            msg_txt = f"技能威力提升！当前倍率: {r['player_skill_mul'][idx]:.2f}x"
                                        elif buff['type'] == 'crit_rate':
                                            # 暴击率提升
                                            r['player_crit'][idx] = min(1.0, r['player_crit'][idx] + buff['value'])
                                            msg_txt = f"暴击率提升！当前暴击率: {int(r['player_crit'][idx] * 100)}%"

                                        # 广播效果，这样客户端才会显示新血量
                                        self.broadcast_room(rid, {
                                            'type': 'player_update',
                                            'user': current_user,
                                            'crit': r['player_crit'][idx],
                                            'skill_mul': r['player_skill_mul'][idx],
                                            'hp': r['player_hp'][idx],
                                            'max_hp': r['player_max_hp'][idx],
                                            'mp': r['player_mp'][idx],
                                            'max_mp': r['player_max_mp'][idx],
                                            'atk': r['player_atk'][idx]
                                        })
                                        # 私发一条提示
                                        self.send_json(conn,
                                                       {'type': 'info', 'msg': f"获得增益: {buff['name']} ({msg_txt})"})

                    elif cmd == 'leave_room':
                        self.cleanup_user_room(current_user)
                        self.send_json(conn, {'status': 'success', 'msg': '已离开'})

                    elif cmd == 'update_profile':
                        old_pwd = request.get('old_password')
                        new_name = request.get('new_username')
                        new_pwd = request.get('new_password')

                        if not old_pwd:
                            self.send_json(conn, {'status': 'fail', 'msg': '必须提供旧密码'})
                            continue

                        # 数据库操作
                        ok, msg = self.db.update_profile(current_user, old_pwd, new_name, new_pwd)

                        if ok:
                            # 修改成功，强制下线
                            self.send_json(conn, {'status': 'success', 'action': 'logout', 'msg': msg})
                            self.cleanup_user_room(current_user)
                            with self.lock:
                                if current_user in self.logged_in_users:
                                    del self.logged_in_users[current_user]
                            current_user = None
                        else:
                            self.send_json(conn, {'status': 'fail', 'msg': msg})

                    elif cmd == 'delete_self':
                        # [新增] 用户自行注销账号
                        if current_user == 'admin':
                            self.send_json(conn, {'status': 'fail', 'msg': '管理员账号不可注销'})
                        else:
                            # 1. 清理房间
                            self.cleanup_user_room(current_user)

                            # 2. 删除数据
                            ok, msg = self.db.delete_user(current_user)

                            if ok:
                                # 3. 清理在线状态
                                with self.lock:
                                    if current_user in self.logged_in_users:
                                        del self.logged_in_users[current_user]
                                    if conn in self.clients:
                                        del self.clients[conn]

                                # 4. 发送成功并重置状态 (复用 exit 的前端逻辑)
                                self.send_json(conn, {'status': 'success', 'action': 'exit', 'msg': '账号已永久注销'})
                                current_user = None
                            else:
                                self.send_json(conn, {'status': 'fail', 'msg': msg})

                    elif cmd == 'exit':

                        # [修复] 退出登录逻辑：清理状态但不段开连接

                        # 1. 先清理玩家在房间里的数据

                        self.cleanup_user_room(current_user)

                        # 2. 清理在线列表记录

                        with self.lock:

                            if current_user in self.logged_in_users:
                                del self.logged_in_users[current_user]

                            if conn in self.clients:
                                del self.clients[conn]

                        # 3. 告诉客户端：注销成功，可以切回登录页了

                        self.send_json(conn, {'status': 'success', 'action': 'exit', 'msg': '已注销'})

                        # 4. 关键：重置当前用户变量，但不要 break！

                        # 保持 while 循环运行，这样 Socket 连接还在，用户可以重新登录

                        current_user = None

                    elif cmd == 'chat':
                        content = request.get('content')
                        if current_user and content:
                            # 构建聊天消息包
                            chat_msg = {
                                'type': 'chat_message',
                                'sender': current_user,
                                'content': content,
                                'time': time.strftime("%H:%M:%S", time.localtime())
                            }
                            # 广播给所有在线用户
                            with self.lock:
                                for c_conn in self.clients:
                                    self.send_json(c_conn, chat_msg)

                    # === [修复] 管理员指令处理 (之前完全缺失) ===
                    elif cmd == 'admin_list_users':
                        if self.user_roles.get(current_user) == 'admin':
                            u_list = self.db.list_users()
                            self.send_json(conn, {'type': 'admin_users', 'users': u_list})
                        else:
                            self.send_json(conn, {'type': 'error', 'msg': '权限不足'})

                    elif cmd == 'admin_stats':
                        # [修改] 开放给所有用户查看数据大屏
                        # if self.user_roles.get(current_user) == 'admin':
                        stats = self.db.get_stats()
                        self.send_json(conn, {'type': 'admin_stats', 'stats': stats})

                    elif cmd == 'admin_delete_user':
                        if self.user_roles.get(current_user) == 'admin':
                            target = request.get('target_user')
                            ok, res = self.db.delete_user(target)
                            # 如果删的是在线用户，强制踢下线
                            if ok and target in self.logged_in_users:
                                try:
                                    t_conn = self.logged_in_users[target]
                                    self.send_json(t_conn, {'status': 'success', 'action': 'logout',
                                                            'msg': '您已被管理员强制下线'})
                                    t_conn.close()
                                except:
                                    pass
                                del self.logged_in_users[target]

                            self.send_json(conn, {'type': 'admin_action_result', 'ok': ok, 'msg': res})
                            # 刷新列表
                            u_list = self.db.list_users()
                            self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_create_user':
                        if self.user_roles.get(current_user) == 'admin':
                            nu, np, nr = request.get('new_user'), request.get('new_pwd'), request.get('new_role')
                            ok, res = self.db.register(nu, np, nr)
                            self.send_json(conn, {'type': 'admin_action_result', 'ok': ok, 'msg': res})
                            # 刷新列表
                            u_list = self.db.list_users()
                            self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_query_records':
                        if self.user_roles.get(current_user) == 'admin':
                            # 正确：调用 query_records
                            recs = self.db.query_records()
                            self.send_json(conn, {'type': 'admin_records', 'records': recs})

                    elif cmd == 'admin_add_record':
                        if self.user_roles.get(current_user) == 'admin':
                            try:
                                target_u = request.get('target_user')
                                boss = request.get('boss_name')
                                dmg = request.get('damage')
                                res = request.get('result')

                                # 调用数据库添加
                                self.db.add_record(target_u, boss, int(dmg), res)
                                self.send_json(conn, {'type': 'admin_action_result', 'ok': True, 'msg': '战绩添加成功'})
                                # 刷新记录
                                recs = self.db.query_records()
                                self.send_json(conn, {'type': 'admin_records', 'records': recs})
                            except Exception as e:
                                self.send_json(conn,
                                               {'type': 'admin_action_result', 'ok': False, 'msg': f'添加失败: {e}'})

                    elif cmd == 'admin_ban_user':
                        if self.user_roles.get(current_user) == 'admin':
                            target = request.get('target_user')
                            if target == 'admin':
                                self.send_json(conn,
                                               {'type': 'admin_action_result', 'ok': False, 'msg': '不可封禁超管'})
                            else:
                                ok = self.db.ban_user(target)
                                if ok: self.force_logout(target)  # 封禁同时踢下线
                                self.send_json(conn, {'type': 'admin_action_result', 'ok': ok, 'msg': '操作成功'})
                                # 刷新列表
                                u_list = self.db.list_users()
                                self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_unban_user':
                        if self.user_roles.get(current_user) == 'admin':
                            target = request.get('target_user')
                            ok = self.db.unban_user(target)
                            self.send_json(conn, {'type': 'admin_action_result', 'ok': ok, 'msg': '解封成功'})
                            # 刷新列表
                            u_list = self.db.list_users()
                            self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_set_vip':
                        if self.user_roles.get(current_user) == 'admin':
                            target = request.get('target_user')
                            is_vip = request.get('is_vip')
                            ok = self.db.set_vip_status(target, is_vip)
                            # Update in-memory status if user is online
                            if ok:
                                self.user_vips[target] = is_vip

                            self.send_json(conn, {'type': 'admin_action_result', 'ok': ok, 'msg': 'VIP状态更新成功'})
                            # 刷新列表
                            u_list = self.db.list_users()
                            self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_kick_user':
                        if self.user_roles.get(current_user) == 'admin':
                            target = request.get('target_user')
                            if target == 'admin':
                                self.send_json(conn,
                                               {'type': 'admin_action_result', 'ok': False, 'msg': '不可踢出超管'})
                            else:
                                self.force_logout(target)
                                self.send_json(conn,
                                               {'type': 'admin_action_result', 'ok': True, 'msg': f'已踢出 {target}'})
                                # 刷新列表
                                u_list = self.db.list_users()
                                self.send_json(conn, {'type': 'admin_users', 'users': u_list})

                    elif cmd == 'admin_shutdown':
                        if self.user_roles.get(current_user) == 'admin':
                            # 广播关服消息
                            for c in self.clients:
                                try:
                                    self.send_json(c, {'type': 'server_shutdown', 'msg': '服务器正在关闭...'})
                                except:
                                    pass
                            # 这里的停止逻辑比较简单，实际可能需要更优雅的退出
                            import os
                            os._exit(0)

                    elif cmd == 'admin_generate_mock_data':
                        if self.user_roles.get(current_user) == 'admin':
                            self.db.generate_mock_data()
                            self.send_json(conn, {'type': 'admin_action_result', 'ok': True, 'msg': '测试数据生成完毕'})
                            # 刷新相关数据
                            self.send_json(conn, {'type': 'admin_stats', 'stats': self.db.get_stats()})
                            self.send_json(conn, {'type': 'admin_records', 'records': self.db.query_records()})

            except Exception as e:
                print(f"Server error handling {current_user}: {e}")
                break

        self.cleanup_user_room(current_user)
        with self.lock:
            if conn in self.clients: del self.clients[conn]
            if current_user in self.logged_in_users: del self.logged_in_users[current_user]
        conn.close()

    def start(self):
        try:
            while True:
                conn, addr = self.server_socket.accept()
                threading.Thread(target=self.handle_client, args=(conn, addr), daemon=True).start()
        except KeyboardInterrupt:
            pass
        finally:
            self.server_socket.close()


if __name__ == '__main__':
    GameServer().start()