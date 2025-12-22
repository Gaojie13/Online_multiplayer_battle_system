# -*- coding: utf-8 -*-

# 网络配置
# --- ⚠️ 本地测试请务必使用 127.0.0.1 ---
HOST = '127.0.0.1'
# HOST = '156.245.203.195'  # 只有部署到云服务器时才解开这行
PORT = 8080         # 通信端口
BUF_SIZE = 4096     # 缓冲区大小

# 数据库配置
DB_NAME = "game_data.db"

# 游戏规则配置
MAX_ROOMS = 10      # 最大房间数
ROOM_CAPACITY = 3   # 每个房间最大人数

# 角色定义
ROLES = {
    "warrior": {"name": "狂战士", "hp": 2000, "atk": 250, "speed": 10, "img": "picture/warrior.png"},
    "mage":    {"name": "大法师", "hp": 1200, "atk": 400, "speed": 15, "img": "picture/mage.png"},
    "tank":    {"name": "圣骑士", "hp": 3000, "atk": 150, "speed": 5, "img": "picture/tank.png"},
}

# 每个角色独立技能组
ROLE_SKILLS = {
    "warrior": [
        {"code": "w_strike", "name": "猛击", "power": 1.0, "prob": 0.6},
        {"code": "w_rend", "name": "撕裂", "power": 1.6, "prob": 0.3},
        {"code": "w_berserk", "name": "暴怒突刺", "power": 2.2, "prob": 0.1},
    ],
    "mage": [
        {"code": "m_bolt", "name": "魔弹", "power": 1.2, "prob": 0.6},
        {"code": "m_blast", "name": "火焰弹", "power": 1.8, "prob": 0.3},
        {"code": "m_heal", "name": "法力回流", "power": -0.4, "prob": 0.1},
    ],
    "tank": [
        {"code": "t_smash", "name": "重击", "power": 0.9, "prob": 0.7},
        {"code": "t_guard", "name": "守护反击", "power": 1.4, "prob": 0.25},
        {"code": "t_shout", "name": "嘲讽怒吼", "power": 0.0, "prob": 0.05},
    ]
}

# BOSS 关卡配置
BOSS_LEVELS = [
    {"id": 1, "name": "史莱姆王", "hp": 5000, "atk": 20},
    {"id": 2, "name": "黑暗骑士", "hp": 12000, "atk": 45},
    {"id": 3, "name": "终焉之龙", "hp": 30000, "atk": 80},
]

# BOSS技能
BOSS_SKILLS = {
    1: [
        {"code": "b_smack", "name": "黏液拍击", "power": 0.8, "prob": 0.7, "target": "single"},
        {"code": "b_splash", "name": "黏液飞溅", "power": 0.5, "prob": 0.3, "target": "all"},
    ],
    2: [
        {"code": "b_slash", "name": "黑暗斩", "power": 1.2, "prob": 0.6, "target": "single"},
        {"code": "b_charge", "name": "冲锋撞击", "power": 1.0, "prob": 0.4, "target": "all"},
    ],
    3: [
        {"code": "b_fire", "name": "龙焰吐息", "power": 1.6, "prob": 0.6, "target": "all"},
        {"code": "b_tail", "name": "尾刃", "power": 1.4, "prob": 0.4, "target": "single"},
    ]
}

# 词条（buff）库
BUFF_POOL = [
    {"code": "atk_up", "name": "攻击强化(+20%)", "type": "atk_mul", "value": 1.2},
    {"code": "heal_small", "name": "小幅回复(50%)", "type": "heal", "value": 1.5},
    {"code": "shield", "name": "护盾(减伤50% 下一次)", "type": "shield", "value": 0.5},
    {"code": "crit_boost", "name": "暴击倾向(技能威力+30%)", "type": "skill_mul", "value": 1.3},
    {"code": "hp_up", "name": "生命上限+20%", "type": "max_hp", "value": 1.2},
]