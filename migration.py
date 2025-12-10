import streamlit as st
import google.generativeai as genai
import os
import time
from dotenv import load_dotenv
import utils
import database

# ==========================================
# 1. 初始化与配置
# ==========================================
load_dotenv()

# 初始化数据库 (确保表存在)
database.init_db()

# 配置 Gemini API
api_key = os.getenv("GEMINI_API_KEY")
# 优先读取环境变量的模型，默认回退到 2.5-flash-lite (速度快，成本低)
model_name = os.getenv("MODEL_NAME", "gemini-2.5-flash-lite")

if not api_key:
    st.error("⚠️ 未检测到 GEMINI_API_KEY，请检查 .env 文件配置！")
    st.stop()
else:
    genai.configure(api_key=api_key)

# ==========================================
# 2. Session State (会话状态管理)
# ==========================================
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_info = None  # 格式: {'id': 1, 'is_admin': 0, 'username': 'xx'}
if 'current_page' not in st.session_state:
    st.session_state.current_page = "login"
if 'active_agent_id' not in st.session_state:
    st.session_state.active_agent_id = None

# ==========================================
# 3. 页面功能模块
# ==========================================

def page_login_register():
    """登录与注册页面"""
    st.title("🔐 局域网 AI 终端登录")
    st.caption("Powered By AcceleratorPan")
    
    tab1, tab2 = st.tabs(["登录", "注册"])
    
    # --- 登录 ---
    with tab1:
        username = st.text_input("用户名", key="login_user")
        password = st.text_input("密码", type="password", key="login_pwd")
        if st.button("登录", use_container_width=True):
            pwd_hash = utils.hash_password(password)
            user = database.login_user(username, pwd_hash)
            if user:
                st.success("登录成功！正在跳转...")
                st.session_state.logged_in = True
                st.session_state.user_info = {'id': user[0], 'is_admin': user[1], 'username': username}
                st.session_state.current_page = "dashboard"
                st.rerun()
            else:
                st.error("用户名或密码错误")

    # --- 注册 ---
    with tab2:
        new_user = st.text_input("新用户名", key="reg_user")
        new_pwd = st.text_input("设置密码", type="password", key="reg_pwd")
        invite_code = st.text_input("邀请码 (有效期5分钟)", key="reg_code")
        
        if st.button("注册", use_container_width=True):
            is_valid, msg = utils.verify_invite_code(invite_code)
            if not is_valid:
                st.error(f"注册失败: {msg}")
            else:
                pwd_hash = utils.hash_password(new_pwd)
                if database.register_user(new_user, pwd_hash):
                    st.success("注册成功！请切换到“登录”标签页进行登录。")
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
        if st.button("🚪 退出登录", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.user_info = None
            st.session_state.active_agent_id = None
            st.rerun()

    st.title("🤖 智能体管理中心")

    # --- 管理员特权区域 ---
    target_user_id = user['id']
    if user['is_admin']:
        st.info("🔧 管理员模式：您可以管理全站用户的智能体")
        
        with st.expander("🔑 工具箱：生成邀请码"):
            if st.button("生成新邀请码"):
                code = utils.generate_invite_code()
                st.success("邀请码已生成 (5分钟内有效):")
                st.code(code, language="text")
        
        # 选择要管理的用户
        all_users = database.get_all_users()
        user_options = {u[1]: u[0] for u in all_users}
        
        # 找出当前选中的用户（默认为自己）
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
        # agents表结构: 0:id, 1:user_id, 2:name, 3:gender, 4:personality ...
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

    # --- 1. 获取智能体基础信息 (静态数据) ---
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

    # 解包静态数据 (注意：不再从这里解包 is_generating，防止索引错位)
    agent_id = agent_data[0]
    agent_name = agent_data[2]
    
    # --- 2. 获取实时状态 (动态数据) ---
    # [关键修复]：强制使用 database.get_agent_status 通过字段名查询，解决索引错位问题
    is_generating_db = database.get_agent_status(agent_id)

    # --- 3. 侧边栏与导航 ---
    with st.sidebar:
        st.button("🔙 返回列表", on_click=lambda: st.session_state.update(current_page="dashboard"))
        st.divider()
        st.markdown("### 🛠️ 应急操作")
        if st.button("⚠️ 强制重置状态", help="如果 AI 卡在思考中无法恢复，点击此按钮"):
            database.set_agent_generating(agent_id, False)
            st.rerun()

    # --- 4. 顶部标题栏 ---
    status_icon = "🟢 在线" if not is_generating_db else "🤔 思考中..."
    st.title(f"{agent_name}")
    st.caption(f"状态: {status_icon}")

    # --- 5. 加载并显示历史消息 ---
    messages = database.get_messages(agent_id)
    gemini_history = []
    
    for msg in messages:
        msg_id, role, content = msg
        display_role = "assistant" if role == "model" else "user"
        avatar = "🧑‍💻" if display_role == "user" else "🦋"
        
        with st.chat_message(display_role, avatar=avatar):
            st.markdown(content)
            # 仅在非生成状态下允许撤回，防止逻辑冲突
            if display_role == "user" and not is_generating_db:
                if st.button("↩️ 撤回", key=f"recall_{msg_id}", help="撤回此条及之后的所有消息"):
                    database.rollback_message(agent_id, msg_id)
                    st.rerun()
        
        # 构建 API 历史记录
        gemini_history.append({"role": role, "parts": [content]})

    # --- 6. 输入与交互区域 ---
    if is_generating_db:
        # A. 正在生成状态
        st.info(f"⏳ {agent_name} 正在组织语言...")
        
        col_stop, col_dummy = st.columns([1, 4])
        with col_stop:
            if st.button("🛑 停止生成", type="primary"):
                database.set_agent_generating(agent_id, False)
                st.rerun()
        
        # 自动轮询：每 1.5 秒刷新一次页面，检查生成是否完成（或被其他端停止）
        time.sleep(1.5)
        st.rerun()
        
    else:
        # B. 空闲状态
        if user_input := st.chat_input("和她聊聊..."):
            # 1. 锁定数据库
            database.set_agent_generating(agent_id, True)
            
            # 2. 存入用户消息
            database.save_message(agent_id, "user", user_input)
            
            # 3. 界面即时反馈 (显示用户刚发的消息)
            with st.chat_message("user", avatar="🧑‍💻"):
                st.markdown(user_input)

            # 4. 调用 AI 生成
            with st.chat_message("assistant", avatar="🦋"):
                placeholder = st.empty()
                full_response = ""
                
                # 构建 System Prompt
                try:
                    raw_rules = agent_data[7]
                    rule_lines = [r for r in raw_rules.split('\n') if r.strip()]
                    formatted_rules = "\n".join([f"{i+1}. {rule}" for i, rule in enumerate(rule_lines)])
                    
                    sys_prompt = f"""你现在的身份是：{agent_name} (性别: {agent_data[3]})
用户称呼：{agent_data[5]} (性别: {agent_data[6]})
你的核心性格：{agent_data[4]}
                    
【必须遵守的行为准则】
{formatted_rules}
                    
注意：请保持沉浸式对话，多描写动作和神态，不要跳出人设。
"""
                    
                    # 实例化模型
                    model = genai.GenerativeModel(
                        model_name=model_name,
                        system_instruction=sys_prompt
                    )
                    
                    # 启动对话 (除去最后一条刚刚存入的 user message，防止重复? Gemini SDK处理较好，全传即可)
                    chat = model.start_chat(history=gemini_history)
                    
                    # 流式生成
                    response_stream = chat.send_message(user_input, stream=True)
                    
                    for chunk in response_stream:
                        # 循环内检查：如果锁被解开（比如点了停止），立即中断
                        if not database.get_agent_status(agent_id):
                            full_response += " [已中断]"
                            break
                        
                        if chunk.text:
                            full_response += chunk.text
                            placeholder.markdown(full_response + "▌")
                    
                    # 显示最终结果
                    placeholder.markdown(full_response)
                    
                    # 5. 存入 AI 回复
                    database.save_message(agent_id, "model", full_response)
                    
                except Exception as e:
                    st.error(f"生成过程发生错误: {e}")
                    # 即使出错，也可以选择记录错误信息或者不做任何操作
                
                finally:
                    # 6. 【关键】无论成功还是失败，最后必须解锁！
                    database.set_agent_generating(agent_id, False)
                    st.rerun()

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