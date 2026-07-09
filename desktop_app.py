"""
个人财务记账与消费分析系统 - tkinter 桌面端
复用 Web 端的 SQLite 数据库 (instance/finance.db)
"""
import sqlite3
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta
from collections import defaultdict

# 数据库路径
DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'finance.db')

# 预设分类
EXPENSE_CATEGORIES = [
    '餐饮美食', '交通出行', '购物消费', '住房物业',
    '医疗健康', '教育学习', '休闲娱乐', '通讯网络',
    '服饰美容', '人情往来', '生活日用', '其他支出'
]
INCOME_CATEGORIES = [
    '工资薪酬', '奖金绩效', '投资收益', '兼职副业',
    '红包收入', '退款报销', '其他收入'
]


class FinanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title('个人财务记账与消费分析系统')
        self.root.geometry('1100x700')
        self.root.configure(bg='#f1f5f9')

        # 用户ID（桌面端默认使用 demo 用户 id=1）
        self.user_id = 1

        # 样式配置
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self._setup_styles()

        # 主布局
        self._build_ui()

        # 检查数据库
        if not os.path.exists(DB_PATH):
            messagebox.showwarning('提示', '数据库未找到，请先在 Web 端运行一次 app.py 初始化数据库。')

    def _setup_styles(self):
        """配置 ttk 样式"""
        self.style.configure('Card.TFrame', background='white', relief='solid', borderwidth=1)
        self.style.configure('Header.TLabel', font=('微软雅黑', 18, 'bold'), foreground='#1e293b', background='#f1f5f9')
        self.style.configure('SubHeader.TLabel', font=('微软雅黑', 12, 'bold'), foreground='#475569', background='white')
        self.style.configure('StatValue.TLabel', font=('微软雅黑', 20, 'bold'), foreground='#1e293b', background='white')
        self.style.configure('StatLabel.TLabel', font=('微软雅黑', 10), foreground='#64748b', background='white')
        self.style.configure('Primary.TButton', font=('微软雅黑', 10, 'bold'), background='#6366f1')
        self.style.configure('Danger.TButton', font=('微软雅黑', 10))

    def _get_db(self):
        """获取数据库连接"""
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def _build_ui(self):
        """构建主界面"""
        # 顶部标题栏
        header_frame = tk.Frame(self.root, bg='#6366f1', height=60)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        title = tk.Label(header_frame, text='💰 个人财务记账与消费分析系统', font=('微软雅黑', 16, 'bold'),
                         fg='white', bg='#6366f1')
        title.pack(side=tk.LEFT, padx=20, pady=15)

        # 标签页容器
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # 各标签页
        self._build_dashboard_tab()
        self._build_record_tab()
        self._build_statistics_tab()
        self._build_budget_tab()

    # ==================== Dashboard 标签页 ====================

    def _build_dashboard_tab(self):
        self.dash_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.dash_frame, text='📊 仪表盘')

        # 概览卡片
        cards_frame = tk.Frame(self.dash_frame, bg='#f1f5f9')
        cards_frame.pack(fill=tk.X, padx=15, pady=15)

        self.card_income = self._create_stat_card(cards_frame, '本月收入', '¥ 0.00', '#059669')
        self.card_income.pack(side=tk.LEFT, padx=5, expand=True, fill=tk.BOTH)
        self.card_expense = self._create_stat_card(cards_frame, '本月支出', '¥ 0.00', '#DC2626')
        self.card_expense.pack(side=tk.LEFT, padx=5, expand=True, fill=tk.BOTH)
        self.card_balance = self._create_stat_card(cards_frame, '本月结余', '¥ 0.00', '#6366F1')
        self.card_balance.pack(side=tk.LEFT, padx=5, expand=True, fill=tk.BOTH)
        self.card_count = self._create_stat_card(cards_frame, '本月笔数', '0', '#8B5CF6')
        self.card_count.pack(side=tk.LEFT, padx=5, expand=True, fill=tk.BOTH)

        # 近期记录
        rec_label = tk.Label(self.dash_frame, text='近期交易记录', font=('微软雅黑', 12, 'bold'),
                             fg='#1e293b', bg='#f1f5f9')
        rec_label.pack(anchor=tk.W, padx=15, pady=(10, 0))

        # 记录表格
        columns = ('日期', '类型', '分类', '金额', '备注')
        self.rec_tree = ttk.Treeview(self.dash_frame, columns=columns, show='headings', height=12)
        for col in columns:
            self.rec_tree.heading(col, text=col)
            self.rec_tree.column(col, width=140, anchor='center')
        self.rec_tree.column('备注', width=300, anchor='w')

        scrollbar = ttk.Scrollbar(self.dash_frame, orient=tk.VERTICAL, command=self.rec_tree.yview)
        self.rec_tree.configure(yscrollcommand=scrollbar.set)

        self.rec_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(15, 0), pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 15), pady=10)

        # 刷新按钮
        btn_frame = tk.Frame(self.dash_frame, bg='#f1f5f9')
        btn_frame.pack(fill=tk.X, padx=15, pady=5)
        ttk.Button(btn_frame, text='🔄 刷新数据', command=self._refresh_dashboard).pack(side=tk.RIGHT)

        self._refresh_dashboard()

    def _create_stat_card(self, parent, label, value, color):
        card = tk.Frame(parent, bg='white', relief='solid', bd=1, highlightbackground='#e2e8f0')
        inner = tk.Frame(card, bg='white')
        inner.pack(padx=15, pady=12, fill=tk.BOTH, expand=True)
        lbl = tk.Label(inner, text=label, font=('微软雅黑', 10), fg='#64748b', bg='white')
        lbl.pack(anchor=tk.W)
        val = tk.Label(inner, text=value, font=('微软雅黑', 18, 'bold'), fg=color, bg='white')
        val.pack(anchor=tk.W, pady=(2, 0))
        card.val_label = val
        return card

    def _refresh_dashboard(self):
        conn = self._get_db()
        now = datetime.now()
        start = datetime(now.year, now.month, 1).date()
        if now.month == 12:
            end = datetime(now.year + 1, 1, 1).date()
        else:
            end = datetime(now.year, now.month + 1, 1).date()

        # 统计数据
        cur = conn.execute(
            'SELECT type, SUM(amount) as total FROM records WHERE user_id=? AND date>=? AND date<? GROUP BY type',
            (self.user_id, start.isoformat(), end.isoformat())
        )
        totals = {row['type']: row['total'] for row in cur.fetchall()}
        income = totals.get('income', 0)
        expense = totals.get('expense', 0)

        cur = conn.execute(
            'SELECT COUNT(*) as cnt FROM records WHERE user_id=? AND date>=? AND date<?',
            (self.user_id, start.isoformat(), end.isoformat())
        )
        count = cur.fetchone()['cnt']

        self.card_income.val_label.config(text=f'¥ {income:,.2f}')
        self.card_expense.val_label.config(text=f'¥ {expense:,.2f}')
        self.card_balance.val_label.config(text=f'¥ {income - expense:,.2f}')
        self.card_count.val_label.config(text=str(count))

        # 近期记录
        for item in self.rec_tree.get_children():
            self.rec_tree.delete(item)

        cur = conn.execute(
            'SELECT date, type, category, amount, description FROM records '
            'WHERE user_id=? ORDER BY date DESC, id DESC LIMIT 50',
            (self.user_id,)
        )
        for row in cur.fetchall():
            type_text = '💰 收入' if row['type'] == 'income' else '💸 支出'
            self.rec_tree.insert('', tk.END, values=(
                row['date'], type_text, row['category'],
                f'¥{row["amount"]:,.2f}', row['description'] or ''
            ))

        conn.close()

    # ==================== 记账标签页 ====================

    def _build_record_tab(self):
        self.rec_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.rec_tab, text='✏️ 记账')

        # 左侧表单
        form_frame = tk.Frame(self.rec_tab, bg='white', relief='solid', bd=1)
        form_frame.pack(side=tk.LEFT, fill=tk.Y, padx=15, pady=15)

        inner = tk.Frame(form_frame, bg='white')
        inner.pack(padx=20, pady=20)

        tk.Label(inner, text='添加收支记录', font=('微软雅黑', 14, 'bold'), fg='#1e293b', bg='white').pack(anchor=tk.W, pady=(0, 15))

        # 类型
        tk.Label(inner, text='类型', font=('微软雅黑', 10), fg='#475569', bg='white').pack(anchor=tk.W)
        self.rec_type_var = tk.StringVar(value='expense')
        type_frame = tk.Frame(inner, bg='white')
        type_frame.pack(fill=tk.X, pady=(2, 10))
        tk.Radiobutton(type_frame, text='支出', variable=self.rec_type_var, value='expense',
                       font=('微软雅黑', 10), bg='white', fg='#DC2626',
                       command=self._on_type_change).pack(side=tk.LEFT, padx=(0, 15))
        tk.Radiobutton(type_frame, text='收入', variable=self.rec_type_var, value='income',
                       font=('微软雅黑', 10), bg='white', fg='#059669',
                       command=self._on_type_change).pack(side=tk.LEFT)

        # 分类
        tk.Label(inner, text='分类', font=('微软雅黑', 10), fg='#475569', bg='white').pack(anchor=tk.W)
        self.cat_combo = ttk.Combobox(inner, values=EXPENSE_CATEGORIES, state='readonly', font=('微软雅黑', 10))
        self.cat_combo.pack(fill=tk.X, pady=(2, 10))
        self.cat_combo.set(EXPENSE_CATEGORIES[0])

        # 金额
        tk.Label(inner, text='金额', font=('微软雅黑', 10), fg='#475569', bg='white').pack(anchor=tk.W)
        self.amount_entry = tk.Entry(inner, font=('微软雅黑', 12), relief='solid', bd=1)
        self.amount_entry.pack(fill=tk.X, pady=(2, 10))

        # 日期
        tk.Label(inner, text='日期', font=('微软雅黑', 10), fg='#475569', bg='white').pack(anchor=tk.W)
        date_frame = tk.Frame(inner, bg='white')
        date_frame.pack(fill=tk.X, pady=(2, 10))
        self.date_entry = tk.Entry(date_frame, font=('微软雅黑', 10), width=12, relief='solid', bd=1)
        self.date_entry.pack(side=tk.LEFT)
        self.date_entry.insert(0, datetime.now().strftime('%Y-%m-%d'))
        ttk.Button(date_frame, text='今天', command=lambda: self.date_entry.delete(0, tk.END) or self.date_entry.insert(0, datetime.now().strftime('%Y-%m-%d'))).pack(side=tk.LEFT, padx=5)

        # 备注
        tk.Label(inner, text='备注', font=('微软雅黑', 10), fg='#475569', bg='white').pack(anchor=tk.W)
        self.desc_entry = tk.Entry(inner, font=('微软雅黑', 10), relief='solid', bd=1)
        self.desc_entry.pack(fill=tk.X, pady=(2, 15))

        # 按钮
        btn_frame = tk.Frame(inner, bg='white')
        btn_frame.pack(fill=tk.X)
        ttk.Button(btn_frame, text='✅ 提交记录', command=self._submit_record,
                   style='Primary.TButton').pack(fill=tk.X)

        # 右侧快速操作
        right_frame = tk.Frame(self.rec_tab, bg='#f1f5f9')
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=15, pady=15)

        tk.Label(right_frame, text='快速记账', font=('微软雅黑', 12, 'bold'), fg='#1e293b', bg='#f1f5f9').pack(anchor=tk.W)

        quick_frame = tk.Frame(right_frame, bg='white', relief='solid', bd=1)
        quick_frame.pack(fill=tk.X, pady=10)

        quick_items = [
            ('🍜 午餐 35元', 'expense', '餐饮美食', 35, '午餐'),
            ('🚇 地铁 6元', 'expense', '交通出行', 6, '地铁通勤'),
            ('☕ 咖啡 25元', 'expense', '餐饮美食', 25, '咖啡'),
            ('🛒 超市 80元', 'expense', '生活日用', 80, '超市购物'),
            ('🍿 电影 50元', 'expense', '休闲娱乐', 50, '电影票'),
            ('💊 买药 45元', 'expense', '医疗健康', 45, '买药'),
            ('💳 话费 100元', 'expense', '通讯网络', 100, '手机话费'),
        ]

        for text, rtype, cat, amt, desc in quick_items:
            btn = tk.Button(quick_frame, text=text, font=('微软雅黑', 10), bg='#f8fafc',
                           relief='solid', bd=1, anchor='w', padx=10, pady=5,
                           command=lambda t=rtype, c=cat, a=amt, d=desc: self._quick_add(t, c, a, d))
            btn.pack(fill=tk.X, padx=10, pady=3)

        # 提示
        tip_frame = tk.Frame(right_frame, bg='#EFF6FF', relief='solid', bd=1)
        tip_frame.pack(fill=tk.X, pady=15)
        tk.Label(tip_frame, text='💡 提示', font=('微软雅黑', 11, 'bold'), fg='#1E40AF', bg='#EFF6FF').pack(anchor=tk.W, padx=10, pady=(10, 0))
        tips = [
            '• 坚持每天记账，养成好习惯',
            '• 分类越精确，分析越有价值',
            '• 配合预算管理，控制消费',
            '• 可同步 Web 端查看可视化图表',
        ]
        for t in tips:
            tk.Label(tip_frame, text=t, font=('微软雅黑', 9), fg='#3B82F6', bg='#EFF6FF', anchor='w').pack(fill=tk.X, padx=10, pady=1)
        tk.Label(tip_frame, text='', bg='#EFF6FF').pack(pady=3)

    def _on_type_change(self):
        if self.rec_type_var.get() == 'income':
            self.cat_combo['values'] = INCOME_CATEGORIES
            self.cat_combo.set(INCOME_CATEGORIES[0])
        else:
            self.cat_combo['values'] = EXPENSE_CATEGORIES
            self.cat_combo.set(EXPENSE_CATEGORIES[0])

    def _submit_record(self):
        try:
            amount = float(self.amount_entry.get())
            if amount <= 0:
                raise ValueError('金额必须大于0')
        except ValueError as e:
            messagebox.showerror('错误', str(e) or '请输入有效金额')
            return

        rec_type = self.rec_type_var.get()
        category = self.cat_combo.get()
        date_str = self.date_entry.get()
        description = self.desc_entry.get()

        try:
            datetime.strptime(date_str, '%Y-%m-%d')
        except ValueError:
            messagebox.showerror('错误', '日期格式无效，请使用 YYYY-MM-DD 格式')
            return

        conn = self._get_db()
        conn.execute(
            'INSERT INTO records (user_id, type, category, amount, date, description, source, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (self.user_id, rec_type, category, amount, date_str, description, 'manual', datetime.now().isoformat())
        )
        conn.commit()
        conn.close()

        messagebox.showinfo('成功', f'已记录：{"收入" if rec_type == "income" else "支出"} ¥{amount:,.2f}')
        self.amount_entry.delete(0, tk.END)
        self.desc_entry.delete(0, tk.END)
        self._refresh_dashboard()

    def _quick_add(self, rec_type, category, amount, description):
        conn = self._get_db()
        conn.execute(
            'INSERT INTO records (user_id, type, category, amount, date, description, source, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (self.user_id, rec_type, category, amount, datetime.now().strftime('%Y-%m-%d'),
             description, 'manual', datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
        self._refresh_dashboard()

    # ==================== 统计分析标签页 ====================

    def _build_statistics_tab(self):
        self.stat_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.stat_tab, text='📈 统计分析')

        # 月份选择
        ctrl_frame = tk.Frame(self.stat_tab, bg='#f1f5f9')
        ctrl_frame.pack(fill=tk.X, padx=15, pady=(15, 5))

        tk.Label(ctrl_frame, text='选择月份:', font=('微软雅黑', 10), fg='#475569', bg='#f1f5f9').pack(side=tk.LEFT)
        self.stat_month_var = tk.StringVar(value=datetime.now().strftime('%Y-%m'))
        month_entry = tk.Entry(ctrl_frame, textvariable=self.stat_month_var, font=('微软雅黑', 10),
                               width=10, relief='solid', bd=1)
        month_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(ctrl_frame, text='查询', command=self._refresh_statistics).pack(side=tk.LEFT, padx=5)

        # 统计结果展示
        self.stat_text = tk.Text(self.stat_tab, font=('Consolas', 10), bg='white', relief='solid', bd=1,
                                  padx=15, pady=15)
        self.stat_text.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        # 导出按钮
        btn_frame = tk.Frame(self.stat_tab, bg='#f1f5f9')
        btn_frame.pack(fill=tk.X, padx=15, pady=(0, 10))
        ttk.Button(btn_frame, text='📄 复制到剪贴板', command=self._copy_stats).pack(side=tk.RIGHT, padx=5)

        self._refresh_statistics()

    def _refresh_statistics(self):
        month = self.stat_month_var.get()
        try:
            year, month_num = month.split('-')
            y, m = int(year), int(month_num)
            start = datetime(y, m, 1).date()
            if m == 12:
                end = datetime(y + 1, 1, 1).date()
            else:
                end = datetime(y, m + 1, 1).date()
        except (ValueError, IndexError):
            messagebox.showerror('错误', '月份格式无效，请使用 YYYY-MM 格式')
            return

        conn = self._get_db()
        cur = conn.execute(
            'SELECT type, category, amount, description, date FROM records '
            'WHERE user_id=? AND date>=? AND date<? ORDER BY date DESC',
            (self.user_id, start.isoformat(), end.isoformat())
        )
        records = cur.fetchall()

        expenses = [r for r in records if r['type'] == 'expense']
        incomes = [r for r in records if r['type'] == 'income']

        total_expense = sum(r['amount'] for r in expenses)
        total_income = sum(r['amount'] for r in incomes)

        # 分类统计
        cat_totals = defaultdict(float)
        for r in expenses:
            cat_totals[r['category']] += r['amount']

        self.stat_text.delete(1.0, tk.END)

        lines = []
        lines.append(f'╔══════════════════════════════════════════╗')
        lines.append(f'║      {year}年{m}月 收支统计分析报告         ║')
        lines.append(f'╚══════════════════════════════════════════╝')
        lines.append('')
        lines.append(f'  📊 收支概览')
        lines.append(f'  ─────────────────────────────')
        lines.append(f'  总收入:  ¥{total_income:>10,.2f}')
        lines.append(f'  总支出:  ¥{total_expense:>10,.2f}')
        lines.append(f'  结  余:  ¥{total_income - total_expense:>10,.2f}')
        if total_income > 0:
            lines.append(f'  储蓄率:  {(total_income - total_expense) / total_income * 100:>9.1f}%')
        lines.append(f'  总笔数:  {len(records):>10}')
        lines.append('')
        lines.append(f'  📈 支出分类占比')
        lines.append(f'  ─────────────────────────────')

        sorted_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
        for cat, amt in sorted_cats:
            pct = (amt / total_expense * 100) if total_expense > 0 else 0
            bar_len = int(pct / 2)
            bar = '█' * bar_len
            lines.append(f'  {cat:<8}  ¥{amt:>8,.2f}  ({pct:>5.1f}%) {bar}')
        lines.append('')

        # Top 5 消费
        top_expenses = sorted(expenses, key=lambda x: x['amount'], reverse=True)[:5]
        if top_expenses:
            lines.append(f'  🔥 Top 5 单笔消费')
            lines.append(f'  ─────────────────────────────')
            for i, r in enumerate(top_expenses, 1):
                lines.append(f'  {i}. ¥{r["amount"]:>8,.2f}  {r["category"]}  {r["description"] or ""}')
            lines.append('')

        # 消费建议
        lines.append(f'  💡 消费建议')
        lines.append(f'  ─────────────────────────────')
        if total_expense == 0:
            lines.append(f'  暂无消费记录')
        else:
            food_pct = (sum(r['amount'] for r in expenses if r['category'] == '餐饮美食') / total_expense * 100) if total_expense > 0 else 0
            if food_pct > 40:
                lines.append(f'  ⚠️ 餐饮支出占 {food_pct:.0f}%，建议减少外卖')
            if total_income > 0 and (total_income - total_expense) / total_income < 0.2:
                lines.append(f'  ⚠️ 储蓄率偏低，建议控制支出')
            shop_total = sum(r['amount'] for r in expenses if r['category'] == '购物消费')
            if shop_total / total_expense > 0.25 if total_expense > 0 else False:
                lines.append(f'  ℹ️ 购物支出占比偏高，注意理性消费')
            if len(lines) < 13:
                lines.append(f'  ✅ 本月消费结构合理，继续保持！')

        self.stat_text.insert(tk.END, '\n'.join(lines))

        conn.close()

    def _copy_stats(self):
        content = self.stat_text.get(1.0, tk.END)
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        messagebox.showinfo('提示', '已复制到剪贴板')

    # ==================== 预算管理标签页 ====================

    def _build_budget_tab(self):
        self.budget_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.budget_tab, text='🎯 预算管理')

        ctrl_frame = tk.Frame(self.budget_tab, bg='#f1f5f9')
        ctrl_frame.pack(fill=tk.X, padx=15, pady=15)

        tk.Label(ctrl_frame, text='月度预算:', font=('微软雅黑', 10, 'bold'), fg='#1e293b', bg='#f1f5f9').pack(side=tk.LEFT)

        self.budget_entry = tk.Entry(ctrl_frame, font=('微软雅黑', 12), width=12, relief='solid', bd=1)
        self.budget_entry.pack(side=tk.LEFT, padx=5)

        tk.Label(ctrl_frame, text='元', font=('微软雅黑', 10), fg='#475569', bg='#f1f5f9').pack(side=tk.LEFT)

        ttk.Button(ctrl_frame, text='💾 保存预算', command=self._save_budget).pack(side=tk.LEFT, padx=10)
        ttk.Button(ctrl_frame, text='🔄 刷新', command=self._refresh_budget).pack(side=tk.LEFT)

        # 预算执行
        self.budget_text = tk.Text(self.budget_tab, font=('Consolas', 10), bg='white', relief='solid', bd=1,
                                    padx=15, pady=15, height=20)
        self.budget_text.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        self._refresh_budget()

    def _refresh_budget(self):
        now = datetime.now()
        conn = self._get_db()

        # 获取预算
        cur = conn.execute(
            'SELECT total_budget FROM budgets WHERE user_id=? AND year=? AND month=?',
            (self.user_id, now.year, now.month)
        )
        budget_row = cur.fetchone()
        # 如果没有当月预算，查全局默认
        if not budget_row:
            cur = conn.execute(
                'SELECT total_budget FROM budgets WHERE user_id=? AND year=? AND month=0',
                (self.user_id, now.year)
            )
            budget_row = cur.fetchone()

        total_budget = budget_row['total_budget'] if budget_row else 0
        self.budget_entry.delete(0, tk.END)
        self.budget_entry.insert(0, str(int(total_budget)) if total_budget else '')

        # 本月支出
        start = datetime(now.year, now.month, 1).date()
        if now.month == 12:
            end = datetime(now.year + 1, 1, 1).date()
        else:
            end = datetime(now.year, now.month + 1, 1).date()

        cur = conn.execute(
            'SELECT category, SUM(amount) as total FROM records '
            'WHERE user_id=? AND type="expense" AND date>=? AND date<? GROUP BY category',
            (self.user_id, start.isoformat(), end.isoformat())
        )
        cat_spent = {row['category']: row['total'] for row in cur.fetchall()}
        total_spent = sum(cat_spent.values())
        days_passed = now.day
        days_in_month = 30
        daily_avg = total_spent / days_passed if days_passed > 0 else 0
        projected = daily_avg * days_in_month

        self.budget_text.delete(1.0, tk.END)
        lines = []
        lines.append(f'╔══════════════════════════════════════════╗')
        lines.append(f'║       {now.year}年{now.month}月 预算执行报告        ║')
        lines.append(f'╚══════════════════════════════════════════╝')
        lines.append('')
        lines.append(f'  月度预算:  ¥{total_budget:>10,.2f}')
        lines.append(f'  已支出:    ¥{total_spent:>10,.2f}')
        lines.append(f'  剩余:      ¥{total_budget - total_spent:>10,.2f}')

        if total_budget > 0:
            pct = total_spent / total_budget * 100
            bar_len = 30
            filled = int(bar_len * pct / 100)
            bar = '█' * min(filled, bar_len) + '░' * (bar_len - filled)
            status = '🔴 已超支' if pct > 100 else ('🟡 接近上限' if pct > 80 else '🟢 正常')
            lines.append(f'  执行进度:  [{bar}] {pct:.1f}% {status}')
            lines.append(f'  日均支出:  ¥{daily_avg:>10,.2f}')
            lines.append(f'  预计全月:  ¥{projected:>10,.2f}')
            if projected > total_budget:
                lines.append(f'  ⚠️ 按当前节奏，月底将超支 ¥{projected - total_budget:,.2f}')
        lines.append('')
        lines.append(f'  分类支出明细:')
        lines.append(f'  {"─" * 40}')

        for cat in EXPENSE_CATEGORIES:
            spent = cat_spent.get(cat, 0)
            bar_len = 20
            cat_pct = (spent / total_budget * 100) if total_budget > 0 else 0
            filled = min(int(bar_len * spent / (total_budget / 4)), bar_len) if total_budget > 0 else 0
            bar = '█' * filled + '░' * (bar_len - filled)
            lines.append(f'  {cat:<8}  ¥{spent:>8,.2f}  [{bar}]')

        self.budget_text.insert(tk.END, '\n'.join(lines))
        conn.close()

    def _save_budget(self):
        try:
            amount = float(self.budget_entry.get())
            if amount < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror('错误', '请输入有效预算金额')
            return

        now = datetime.now()
        conn = self._get_db()

        # 检查是否存在
        cur = conn.execute(
            'SELECT id FROM budgets WHERE user_id=? AND year=? AND month=?',
            (self.user_id, now.year, now.month)
        )
        existing = cur.fetchone()

        if existing:
            conn.execute(
                'UPDATE budgets SET total_budget=?, updated_at=? WHERE id=?',
                (amount, datetime.now().isoformat(), existing['id'])
            )
        else:
            conn.execute(
                'INSERT INTO budgets (user_id, year, month, total_budget, category_budgets, alert_enabled, alert_threshold, created_at, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (self.user_id, now.year, now.month, amount, '{}', 1, 80, datetime.now().isoformat(), datetime.now().isoformat())
            )
        conn.commit()
        conn.close()

        messagebox.showinfo('成功', f'已设置 {now.month}月预算为 ¥{amount:,.2f}')
        self._refresh_budget()


def main():
    root = tk.Tk()
    app = FinanceApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
