import streamlit as st
import google.generativeai as genai
import os
import time
from dotenv import load_dotenv
import utils
import database
# 引入 Cookie 管理库
import extra_streamlit_components as stx

# ==========================================
# 1. 初始化与配置
# ==========================================
load_dotenv()
database.init_db()
# 每次重启服务时，清理过期或残留的邀请码
database.cleanup_expired_invites()

# 配置 Gemini
api_key = os.getenv("GEMINI_API_KEY")
model_name = os.getenv("MODEL_NAME", "gemini-2.5-flash-lite")

if not api_key:
    st.error("⚠️ 未检测到 GEMINI_API_KEY，请检查 .env 文件配置！")
    st.stop()
else:
    genai.configure(api_key=api_key)

# ==========================================
# 2. Cookie 管理器初始化
# ==========================================
# 注意：CookieManager 必须在页面渲染早期初始化
def get_manager():
    return stx.CookieManager()

cookie_manager = get_manager()

# ==========================================
# 3. Session State & 自动登录逻辑
# ==========================================
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_info = None
if 'current_page' not in st.session_state:
    st.session_state.current_page = "login"
if 'active_agent_id' not in st.session_state:
    st.session_state.active_agent_id = None
# 用于处理注册成功后的跳转提示
if 'reg_success_msg' not in st.session_state:
    st.session_state.reg_success_msg = None
# 防止退出后立刻自动登录的标记
if 'just_logged_out' not in st.session_state:
    st.session_state.just_logged_out = False

# --- 自动登录检查 (Remember Me) ---
# 只有在未登录状态下才检查 Cookie
if not st.session_state.logged_in and not st.session_state.just_logged_out:
    # 从浏览器读取名为 'auth_token' 的 cookie
    # 只有在 (未登录) 且 (不是刚点过退出) 的情况下才检查
    token = cookie_manager.get(cookie="auth_token")
    
    if token:
        username = utils.validate_token(token)
        if username:
            # Token 有效，去数据库查用户信息
            # 这是一个简化的查询，我们需要通过 username 查 id 和 is_admin
            # 也可以复用 database.login_user，但不需要校验密码了
            all_users = database.get_all_users() # (id, username, is_admin)
            user_match = next((u for u in all_users if u[1] == username), None)
            
            if user_match:
                st.session_state.logged_in = True
                st.session_state.user_info = {'id': user_match[0], 'is_admin': user_match[2], 'username': user_match[1]}
                st.session_state.current_page = "dashboard"
                # 这里的 rerun 不是必须的，但可以让界面立即刷新
                # st.rerun() 

# ==========================================
# 4. 页面功能模块
# ==========================================

def page_login_register():
    """登录与注册页面"""
    st.title("私人专属情感伴侣")
    st.caption("Powered By AcceleratorPan")
    
    # 检查是否有注册成功的提示需要显示
    if st.session_state.reg_success_msg:
        st.success(st.session_state.reg_success_msg)
        # 显示一次后清除
        st.session_state.reg_success_msg = None
    
    tab1, tab2 = st.tabs(["登录", "注册"])
    
    # --- 登录 ---
        
    with tab1:
        username = st.text_input("用户名", key="login_user")
        password = st.text_input("密码", type="password", key="login_pwd")
        
        # 【功能增加】：Remember Me 复选框
        remember_me = st.checkbox("Remember Me (7天内免登录)")
        
        if st.button("登录", use_container_width=True):
            pwd_hash = utils.hash_password(password)
            user = database.login_user(username, pwd_hash)
            if user:
                st.success("登录成功！")
                st.session_state.logged_in = True
                # 重置退出标记，允许未来自动登录
                st.session_state.just_logged_out = False
                st.session_state.user_info = {'id': user[0], 'is_admin': user[1], 'username': username}
                st.session_state.current_page = "dashboard"
                
                # 【功能增加】：设置 Cookie
                if remember_me:
                    # 生成加密 Token
                    signed_token = utils.generate_signed_token(username, days=7)
                    cookie_manager.set("auth_token", signed_token, expires_at=datetime.now() + timedelta(days=7))
                
                time.sleep(0.5)
                st.rerun()
            else:
                st.error("用户名或密码错误")

    # --- 注册 ---
    with tab2:
        # 1. 初始化一个动态的表单 Key
        if "reg_form_key" not in st.session_state:
            st.session_state.reg_form_key = 0
            
        form_id = st.session_state.reg_form_key
        
        # 2. 使用动态 Key 绑定输入框
        # 每次注册成功 form_id 都会变，从而强制 Streamlit 渲染全新的空白输入框
        new_user = st.text_input("新用户名", key=f"reg_user_{form_id}")
        new_pwd = st.text_input("设置密码", type="password", key=f"reg_pwd_{form_id}")
        invite_code = st.text_input("邀请码 (有效期5分钟)", key=f"reg_code_{form_id}")
        
        if st.button("注册", use_container_width=True):
            # 1. 第一道防线：校验签名格式 (utils)
            # 这可以过滤掉瞎填的乱码，减少数据库查询压力
            is_valid_format, msg = utils.verify_invite_code(invite_code)
            
            # 2. 第二道防线：数据库白名单校验 (database)
            if is_valid_format:
                # 只有格式对了，才去查数据库
                if not database.is_invite_valid_in_db(invite_code):
                    is_valid_format = False
                    msg = "邀请码无效、已过期或已被使用。"
            
            if not is_valid_format:
                st.error(f"注册失败: {msg}")
            else:
                pwd_hash = utils.hash_password(new_pwd)
                if database.register_user(new_user, pwd_hash):
                    # 3. 核销：物理删除该码
                    database.consume_invite_code(invite_code)
                    
                    st.session_state.reg_success_msg = f"🎉 用户 {new_user} 注册成功！"
                    st.session_state.reg_form_key += 1
                    st.rerun()
                else:
                    st.error("该用户名已存在，请更换。")

def page_dashboard():
    """仪表盘：管理智能体"""
    user = st.session_state.user_info
    
    # --- 侧边栏 ---
    with st.sidebar:
        st.title(f"👤 {user['username']}")
        if user['is_admin']:
            st.badge("管理员")
        st.divider()
        
        # 健壮的退出登录逻辑
        if st.button("🚪 退出登录", use_container_width=True):
            # 1. 标记为“刚退出”，防止 Rerun 后自动登录逻辑误判
            st.session_state.just_logged_out = True
            # 2. 清除 Session
            st.session_state.logged_in = False
            st.session_state.user_info = None
            st.session_state.active_agent_id = None
            # 3. 暴力清除 Cookie (双重手段)
            # 手段 A: 尝试删除
            try:
                cookie_manager.delete("auth_token")
            except KeyError:
                pass
            # 手段 B: 强制设置过期 (覆盖旧值，防止 delete 失败)
            # expires_at 设为昨天，浏览器会立即丢弃它
            cookie_manager.set("auth_token", "", expires_at=datetime.now() - timedelta(days=1))
            # 4. 关键：暂停 0.5 秒，给前端一点时间处理 Cookie
            time.sleep(0.5)
            # 5. 刷新页面
            st.rerun()
    st.title("🤖 智能体管理中心")

    # 默认目标是自己
    target_user_id = user['id']
    # --- 管理员特权区域 ---
    if user['is_admin']:
        st.info("🔧 管理员模式：您可以管理全站用户的智能体")
        
        # --- 邀请码工具 ---
        if 'admin_generated_code' not in st.session_state:
            st.session_state.admin_generated_code = None
        # 生成工具 (Expander)
        with st.expander("🔑 工具箱：生成邀请码", expanded=True):
            # expanded=True 让它默认展开，但这还不够
            col_gen, col_clear = st.columns([1, 1])
            with col_gen:
                if st.button("🎲 生成新邀请码", use_container_width=True):
                    # 1. 生成字符串
                    new_code = utils.generate_invite_code()
                    # 2. 立即存入数据库白名单 (有效期300秒)
                    database.store_invite_code(new_code, valid_seconds=300)
                    # 将生成的码存入 Session，这样刷新页面也不会丢
                    st.session_state.admin_generated_code = new_code
                    st.rerun() # 强制刷新，让下方的显示区域更新
            with col_clear:
                if st.button("🗑️ 清空显示", use_container_width=True):
                    st.session_state.admin_generated_code = None
                    st.rerun()
        
        # 3. 将显示区域移到 Expander 逻辑块的下方/外部
        # 这样无论 Expander 是折叠还是展开，邀请码都一直显示，直到你点击清空
        if st.session_state.admin_generated_code:
            st.success("✅ 邀请码生成成功 (5分钟内有效):")
            st.caption("请点击下方代码块右上角的📄按钮进行复制：")
            
            # 使用 st.code，它右上角自带一个标准的复制按钮，非常稳定
            st.code(st.session_state.admin_generated_code, language="text")
            st.divider()
        
        # 选择要管理的用户
        all_users = database.get_all_users()
        user_options = {u[1]: u[0] for u in all_users}
        
        current_index = 0
        if user['username'] in user_options:
             keys = list(user_options.keys())
             if user['username'] in keys:
                 current_index = keys.index(user['username'])

        selected_username = st.selectbox(
            "切换用户空间:", 
            list(user_options.keys()), 
            index=current_index
        )
        target_user_id = user_options[selected_username]
        
    # --- 获取智能体列表 ---
    agents = database.get_user_agents(target_user_id)
    agent_count = len(agents)
    
    if user['is_admin']:
        # 管理员删除用户功能
        # 只有当选中的不是管理员自己时，才显示删除按钮
        if target_user_id != user['id']:
            col_del_info, col_del_btn = st.columns([3, 1])
            with col_del_info:
                st.warning(f"⚠️ 危险操作：这将永久删除用户 [{selected_username}] 及其所有 {len(agents)} 个智能体和聊天记录。")
            with col_del_btn:
                # 使用 popover (Streamlit 1.30+) 做二次确认，或者简单用 key 做区分
                if st.button(f"🗑️ 删除该用户", key=f"btn_del_user_{target_user_id}", type="primary"):
                    database.delete_user(target_user_id)
                    st.success(f"用户 {selected_username} 已被剔除。")
                    time.sleep(1)
                    st.rerun()
    
    # --- 创建限制逻辑 ---
    LIMIT = 3
    can_create = True
    if not user['is_admin'] and agent_count >= LIMIT:
        can_create = False
        st.warning(f"普通用户只能创建 {LIMIT} 个智能体。")

    # --- 创建入口 ---
    if can_create or user['is_admin']:
        if st.button("➕ 创建新智能体"):
            st.session_state.show_create_modal = True

    # --- 创建表单 (Expander 模拟模态框) ---
    if st.session_state.get('show_create_modal', False):
        with st.expander("📝 填写档案", expanded=True):
            with st.form("create_agent_form"):
                c1, c2 = st.columns(2)
                a_name = c1.text_input("智能体名字 (如: 蕾姆)")
                a_gender = c2.selectbox("智能体性别", ["女", "男", "保密"])
                a_personality = st.text_input("性格描述 (如: 毒舌、傲娇、温柔)")
                
                c3, c4 = st.columns(2)
                u_nick = c3.text_input("它怎么称呼你 (如: Master)")
                u_gender = c4.selectbox("你的性别", ["男", "女"])
                
                # 规则限制
                rule_limit = 5 if not user['is_admin'] else 999
                custom_rules = st.text_area(f"自定义规则 (每行一条，最多{rule_limit}条)", height=100)
                
                if st.form_submit_button("立即创建"):
                    rules_list = [r for r in custom_rules.split('\n') if r.strip()]
                    if not user['is_admin'] and len(rules_list) > rule_limit:
                        st.error(f"规则数量超限！普通用户最多 {rule_limit} 条。")
                    elif not a_name:
                        st.error("名字不能为空")
                    else:
                        new_id = database.create_agent(
                            target_user_id, a_name, a_gender, a_personality,
                            u_nick, u_gender, "\n".join(rules_list)
                        )
                        st.session_state.show_create_modal = False
                        st.session_state.active_agent_id = new_id
                        st.session_state.current_page = "chat"
                        st.rerun()

    st.divider()
    
    # --- 智能体列表展示 ---
    if not agents:
        st.info("这里空空如也，快去创建一个专属 AI 吧！")
    
    for agent in agents:
        ag_id, ag_name, ag_pers = agent[0], agent[2], agent[4]
        
        with st.container(border=True):
            col_a, col_b, col_c = st.columns([1, 5, 2])
            with col_a:
                st.write("🤖")
            with col_b:
                st.write(f"**{ag_name}**")
                st.caption(f"性格: {ag_pers}")
            with col_c:
                if st.button("进入聊天", key=f"chat_{ag_id}", use_container_width=True):
                    st.session_state.active_agent_id = ag_id
                    st.session_state.current_page = "chat"
                    st.rerun()
                if st.button("删除", key=f"del_{ag_id}", type="primary", use_container_width=True):
                    database.delete_agent(ag_id)
                    st.rerun()

def page_chat():
    """聊天主页面"""
    if not st.session_state.active_agent_id:
        st.session_state.current_page = "dashboard"
        st.rerun()

    conn = database.get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM agents WHERE id=?", (st.session_state.active_agent_id,))
    agent_data = cursor.fetchone()
    conn.close()
    
    if not agent_data:
        st.error("智能体数据丢失或已被删除")
        time.sleep(2)
        st.session_state.current_page = "dashboard"
        st.rerun()

    agent_id = agent_data[0]
    agent_name = agent_data[2]
    
    # 获取实时状态
    is_generating_db = database.get_agent_status(agent_id)
    
    # ⚡️ 多端自动同步逻辑 (Heartbeat)
    # 只有当当前页面认为“空闲”时，才启动轮询，检查是不是该干活了
    if not is_generating_db:
        # 获取当前页面已加载的消息数量
        current_msgs_count = len(database.get_messages(agent_id))
        
        # 定义一个“碎片”，让它每 3 秒在后台悄悄运行一次
        @st.fragment(run_every=3)
        def auto_sync_status(known_count):
            # 1. 查库：现在的真实状态是什么？
            real_status = database.get_agent_status(agent_id)
            # 2. 查库：现在的真实消息数是多少？
            real_msgs = database.get_messages(agent_id)
            real_count = len(real_msgs)
            
            # ⚡️ 触发条件：
            # A. 数据库变忙了 (设备A开始了) -> 需要刷新页面显示“正在思考”
            # B. 消息变多了 (设备A生成完了，或者设备B刚才错过了状态变化) -> 需要刷新页面显示新消息
            if real_status or (real_count != known_count):
                st.rerun()
        
        # 启动轮询
        auto_sync_status(current_msgs_count)

    with st.sidebar:
        st.button("🔙 返回列表", on_click=lambda: st.session_state.update(current_page="dashboard"))
        st.divider()
        st.markdown("### 🛠️ 应急操作")
        if st.button("⚠️ 强制重置状态", help="如果 AI 卡在思考中无法恢复，点击此按钮"):
            database.set_agent_generating(agent_id, False)
            st.rerun()

    status_icon = "🟢 在线" if not is_generating_db else "🤔 思考中..."
    st.title(f"{agent_name}")
    st.caption(f"状态: {status_icon}")

    messages = database.get_messages(agent_id)
    gemini_history = []
    
    for msg in messages:
        msg_id, role, content = msg
        display_role = "assistant" if role == "model" else "user"
        avatar = "🧑‍💻" if display_role == "user" else "🦋"
        
        with st.chat_message(display_role, avatar=avatar):
            st.markdown(content)
            if display_role == "user" and not is_generating_db:
                if st.button("↩️ 撤回", key=f"recall_{msg_id}", help="撤回此条及之后的所有消息"):
                    database.rollback_message(agent_id, msg_id)
                    st.rerun()
        
        gemini_history.append({"role": role, "parts": [content]})

    if is_generating_db:
        st.info(f"⏳ {agent_name} 正在组织语言... (若多端同步，请稍候)")
         
        col_stop, col_dummy = st.columns([1, 4])
        with col_stop:
            if st.button("🛑 停止生成", type="primary"):
                database.set_agent_generating(agent_id, False)
                st.rerun()
        
        time.sleep(1.5)
        st.rerun()
        
    else:
        if user_input := st.chat_input("和她聊聊..."):
            database.set_agent_generating(agent_id, True)
            database.save_message(agent_id, "user", user_input)
            
            with st.chat_message("user", avatar="🧑‍💻"):
                st.markdown(user_input)

            with st.chat_message("assistant", avatar="🦋"):
                placeholder = st.empty()
                full_response = ""
                
                try:
                    raw_rules = agent_data[7]
                    rule_lines = [r for r in raw_rules.split('\n') if r.strip()]
                    formatted_rules = "\n".join([f"{i+1}. {rule}" for i, rule in enumerate(rule_lines)])
                    
                    sys_prompt = f"""
                    你现在的身份是：{agent_name} (性别: {agent_data[3]})
                    用户称呼：{agent_data[5]} (性别: {agent_data[6]})
                    你的核心性格：{agent_data[4]}
                    
                    【必须遵守的行为准则】
                    {formatted_rules}
                    
                    注意：请保持沉浸式对话，多描写动作和神态，不要跳出人设。
                    """
                    
                    model = genai.GenerativeModel(
                        model_name=model_name,
                        system_instruction=sys_prompt
                    )
                    
                    chat = model.start_chat(history=gemini_history)
                    response_stream = chat.send_message(user_input, stream=True)
                    
                    for chunk in response_stream:
                        if not database.get_agent_status(agent_id):
                            full_response += " [已中断]"
                            break
                        
                        if chunk.text:
                            full_response += chunk.text
                            placeholder.markdown(full_response + "▌")
                    
                    placeholder.markdown(full_response)
                    database.save_message(agent_id, "model", full_response)
                    
                except Exception as e:
                    st.error(f"生成过程发生错误: {e}")
                
                finally:
                    database.set_agent_generating(agent_id, False)
                    st.rerun()

# 为了支持 Cookie 时间设置，需要导入
from datetime import datetime, timedelta

# ==========================================
# 4. 主流程入口
# ==========================================
if __name__ == "__main__":
    if not st.session_state.logged_in:
        page_login_register()
    else:
        if st.session_state.current_page == "dashboard":
            page_dashboard()
        elif st.session_state.current_page == "chat":
            page_chat()