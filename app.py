"""
个人财务记账与消费分析系统 - 主应用
"""
import os
import csv
import io
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, jsonify, make_response
)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

# ==================== 应用初始化 ====================
app = Flask(__name__)
app.config['SECRET_KEY'] = 'finance-app-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///finance.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ==================== 数据模型 ====================

class User(db.Model):
    """用户表"""
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    records = db.relationship('Record', backref='user', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Record(db.Model):
    """收支记录表"""
    __tablename__ = 'records'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    type = db.Column(db.String(10), nullable=False)  # 'income' 或 'expense'
    category = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200))
    date = db.Column(db.Date, nullable=False, default=lambda: datetime.now(timezone.utc).date())
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    source = db.Column(db.String(20), default='manual')  # 'manual', 'import', 'template'

    def to_dict(self):
        return {
            'id': self.id,
            'type': self.type,
            'category': self.category,
            'amount': self.amount,
            'description': self.description,
            'date': self.date.strftime('%Y-%m-%d'),
            'source': self.source,
        }


class Budget(db.Model):
    """预算配置表"""
    __tablename__ = 'budgets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)  # 1-12, 0 表示全局默认
    total_budget = db.Column(db.Float, default=0)  # 月度总预算，0 表示不限制
    category_budgets = db.Column(db.Text, default='{}')  # JSON: {"餐饮美食": 2000, ...}
    alert_enabled = db.Column(db.Boolean, default=True)  # 是否启用提醒
    alert_threshold = db.Column(db.Float, default=80)  # 预警阈值百分比（默认80%）
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref=db.backref('budgets', lazy=True, cascade='all, delete-orphan'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'year', 'month', name='uq_user_budget_month'),
    )

    def get_category_budgets(self):
        import json
        return json.loads(self.category_budgets) if self.category_budgets else {}

    def set_category_budgets(self, data):
        import json
        self.category_budgets = json.dumps(data, ensure_ascii=False)


class Asset(db.Model):
    """资产台账表"""
    __tablename__ = 'assets'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    asset_type = db.Column(db.String(50), nullable=False)  # 现金/储蓄卡/信用卡/投资理财/房产/车辆/电子设备/其他
    amount = db.Column(db.Float, nullable=False, default=0)
    note = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc),
                           onupdate=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref=db.backref('assets', lazy=True, cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'asset_type': self.asset_type,
            'amount': self.amount,
            'note': self.note or '',
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M') if self.created_at else '',
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M') if self.updated_at else '',
        }


class RecordTemplate(db.Model):
    """周期收支模板表"""
    __tablename__ = 'record_templates'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)  # 模板名称
    type = db.Column(db.String(10), nullable=False)  # 'income' 或 'expense'
    category = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200))
    cycle = db.Column(db.String(20), nullable=False, default='monthly')  # daily/weekly/monthly/yearly
    cycle_day = db.Column(db.Integer, default=1)  # 周期内第几天（月:1-28, 周:0-6）
    is_active = db.Column(db.Boolean, default=True)
    last_executed = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship('User', backref=db.backref('templates', lazy=True, cascade='all, delete-orphan'))

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'type': self.type,
            'category': self.category,
            'amount': self.amount,
            'description': self.description,
            'cycle': self.cycle,
            'cycle_day': self.cycle_day,
            'is_active': self.is_active,
            'last_executed': self.last_executed.strftime('%Y-%m-%d') if self.last_executed else None,
        }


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

ASSET_TYPES = [
    '现金', '储蓄卡', '信用卡', '投资理财',
    '房产', '车辆', '电子设备', '其他资产'
]


# ==================== 登录装饰器 ====================

def login_required(f):
    """要求登录的装饰器"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('请先登录后再访问', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


# ==================== 认证路由 ====================

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('请输入用户名和密码', 'danger')
            return render_template('login.html')

        user = User.query.filter_by(username=username).first()
        if user is None or not user.check_password(password):
            flash('用户名或密码错误', 'danger')
            return render_template('login.html')

        session['user_id'] = user.id
        session['username'] = user.username
        flash(f'欢迎回来，{user.username}！', 'success')
        return redirect(url_for('dashboard'))

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        # 验证
        errors = []
        if not username or len(username) < 2:
            errors.append('用户名至少需要2个字符')
        if not email or '@' not in email:
            errors.append('请输入有效的邮箱地址')
        if len(password) < 6:
            errors.append('密码至少需要6个字符')
        if password != confirm_password:
            errors.append('两次密码输入不一致')

        if User.query.filter_by(username=username).first():
            errors.append('用户名已被注册')
        if User.query.filter_by(email=email).first():
            errors.append('邮箱已被注册')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('register.html')

        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash('注册成功，请登录！', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('已退出登录', 'info')
    return redirect(url_for('login'))


# ==================== 核心功能路由 ====================

@app.route('/dashboard')
@login_required
def dashboard():
    """主看板页面"""
    user_id = session['user_id']
    today = datetime.now(timezone.utc).date()
    month_start = today.replace(day=1)

    # 本月汇总
    month_records = Record.query.filter(
        Record.user_id == user_id,
        Record.date >= month_start,
        Record.date <= today
    ).all()

    total_income = sum(r.amount for r in month_records if r.type == 'income')
    total_expense = sum(r.amount for r in month_records if r.type == 'expense')

    # 今日支出
    today_expense = sum(
        r.amount for r in month_records
        if r.type == 'expense' and r.date == today
    )

    # 最近记录
    recent_records = Record.query.filter_by(user_id=user_id)\
        .order_by(Record.date.desc(), Record.created_at.desc())\
        .limit(10).all()

    return render_template('dashboard.html',
        total_income=total_income,
        total_expense=total_expense,
        balance=total_income - total_expense,
        today_expense=today_expense,
        recent_records=recent_records,
    )


@app.route('/records')
@login_required
def records():
    """记录列表页"""
    user_id = session['user_id']
    page = request.args.get('page', 1, type=int)
    per_page = 20
    type_filter = request.args.get('type', '')
    category_filter = request.args.get('category', '')
    month = request.args.get('month', '')

    query = Record.query.filter_by(user_id=user_id)

    if type_filter:
        query = query.filter_by(type=type_filter)
    if category_filter:
        query = query.filter_by(category=category_filter)
    if month:
        try:
            year, month_num = month.split('-')
            start = datetime(int(year), int(month_num), 1).date()
            if int(month_num) == 12:
                end = datetime(int(year) + 1, 1, 1).date()
            else:
                end = datetime(int(year), int(month_num) + 1, 1).date()
            query = query.filter(Record.date >= start, Record.date < end)
        except (ValueError, IndexError):
            pass

    pagination = query.order_by(
        Record.date.desc(), Record.created_at.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)

    return render_template('records.html',
        records=pagination.items,
        pagination=pagination,
        type_filter=type_filter,
        category_filter=category_filter,
        month=month,
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
    )


@app.route('/record/add', methods=['GET', 'POST'])
@login_required
def add_record():
    """添加记录"""
    if request.method == 'POST':
        user_id = session['user_id']
        record_type = request.form.get('type')
        category = request.form.get('category')
        amount = request.form.get('amount', type=float)
        description = request.form.get('description', '').strip()
        date_str = request.form.get('date')

        errors = []
        if record_type not in ('income', 'expense'):
            errors.append('请选择收支类型')
        if not category:
            errors.append('请选择分类')
        if not amount or amount <= 0:
            errors.append('请输入有效金额')
        if not date_str:
            errors.append('请选择日期')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('add_record.html',
                expense_categories=EXPENSE_CATEGORIES,
                income_categories=INCOME_CATEGORIES,
                today=datetime.now(timezone.utc),
            )

        try:
            record_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            flash('日期格式无效', 'danger')
            return render_template('add_record.html',
                expense_categories=EXPENSE_CATEGORIES,
                income_categories=INCOME_CATEGORIES,
                today=datetime.now(timezone.utc),
            )

        record = Record(
            user_id=user_id,
            type=record_type,
            category=category,
            amount=amount,
            description=description,
            date=record_date,
        )
        db.session.add(record)
        db.session.commit()

        flash('记录添加成功！', 'success')
        return redirect(url_for('records'))

    return render_template('add_record.html',
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
        today=datetime.now(timezone.utc),
    )


@app.route('/record/<int:record_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_record(record_id):
    """编辑记录"""
    record = Record.query.get_or_404(record_id)
    if record.user_id != session['user_id']:
        flash('无权操作此记录', 'danger')
        return redirect(url_for('records'))

    if request.method == 'POST':
        record.type = request.form.get('type')
        record.category = request.form.get('category')
        record.amount = request.form.get('amount', type=float)
        record.description = request.form.get('description', '').strip()
        try:
            record.date = datetime.strptime(
                request.form.get('date'), '%Y-%m-%d'
            ).date()
        except ValueError:
            flash('日期格式无效', 'danger')
            return render_template('edit_record.html', record=record,
                expense_categories=EXPENSE_CATEGORIES,
                income_categories=INCOME_CATEGORIES,
            )

        if record.amount <= 0:
            flash('金额必须大于0', 'danger')
            return render_template('edit_record.html', record=record,
                expense_categories=EXPENSE_CATEGORIES,
                income_categories=INCOME_CATEGORIES,
            )

        db.session.commit()
        flash('记录更新成功！', 'success')
        return redirect(url_for('records'))

    return render_template('edit_record.html', record=record,
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
    )


@app.route('/record/<int:record_id>/delete', methods=['POST'])
@login_required
def delete_record(record_id):
    """删除记录"""
    record = Record.query.get_or_404(record_id)
    if record.user_id != session['user_id']:
        return jsonify({'success': False, 'message': '无权操作'}), 403

    db.session.delete(record)
    db.session.commit()
    flash('记录已删除', 'info')
    return redirect(url_for('records'))


# ==================== 数据分析 API ====================

@app.route('/api/stats/summary')
@login_required
def api_summary():
    """月度收支汇总"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.date >= start,
        Record.date < end,
    ).all()

    total_income = sum(r.amount for r in records if r.type == 'income')
    total_expense = sum(r.amount for r in records if r.type == 'expense')

    # 分类统计
    expense_by_category = {}
    income_by_category = {}
    for r in records:
        if r.type == 'expense':
            expense_by_category[r.category] = \
                expense_by_category.get(r.category, 0) + r.amount
        else:
            income_by_category[r.category] = \
                income_by_category.get(r.category, 0) + r.amount

    return jsonify({
        'total_income': round(total_income, 2),
        'total_expense': round(total_expense, 2),
        'balance': round(total_income - total_expense, 2),
        'expense_by_category': expense_by_category,
        'income_by_category': income_by_category,
    })


@app.route('/api/stats/trend')
@login_required
def api_trend():
    """月度趋势（最近6个月）"""
    user_id = session['user_id']
    months = []
    today = datetime.now(timezone.utc).date()

    for i in range(5, -1, -1):
        d = today.replace(day=1) - timedelta(days=1)
        d = d.replace(day=1)
        for _ in range(i):
            if d.month == 12:
                d = d.replace(year=d.year + 1, month=1)
            else:
                d = d.replace(month=d.month + 1)
        months.append(d)

    trend = []
    for m_start in months:
        if m_start.month == 12:
            m_end = m_start.replace(year=m_start.year + 1, month=1)
        else:
            m_end = m_start.replace(month=m_start.month + 1)

        records = Record.query.filter(
            Record.user_id == user_id,
            Record.date >= m_start,
            Record.date < m_end,
        ).all()

        income = sum(r.amount for r in records if r.type == 'income')
        expense = sum(r.amount for r in records if r.type == 'expense')
        trend.append({
            'month': m_start.strftime('%Y-%m'),
            'label': m_start.strftime('%m月'),
            'income': round(income, 2),
            'expense': round(expense, 2),
        })

    return jsonify(trend)


@app.route('/api/stats/daily')
@login_required
def api_daily():
    """本月每日支出趋势"""
    user_id = session['user_id']
    today = datetime.now(timezone.utc).date()
    month_start = today.replace(day=1)

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.date >= month_start,
        Record.date <= today,
        Record.type == 'expense',
    ).all()

    # 按天聚合
    daily = {}
    for r in records:
        day = r.date.day
        daily[day] = daily.get(day, 0) + r.amount

    # 填充整月
    import calendar
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    result = []
    for d in range(1, days_in_month + 1):
        result.append({
            'day': d,
            'amount': round(daily.get(d, 0), 2),
        })

    return jsonify(result)


# ==================== 收支录入模块（增强版） ====================

@app.route('/record/entry', methods=['GET', 'POST'])
@login_required
def record_entry():
    """收支录入页面：包含快捷表单 + 批量导入 + 模板管理"""
    user_id = session['user_id']
    templates = RecordTemplate.query.filter_by(user_id=user_id).order_by(
        RecordTemplate.is_active.desc(), RecordTemplate.created_at.desc()
    ).all()

    if request.method == 'POST':
        action = request.form.get('action', 'single')

        # 单条录入
        if action == 'single':
            return _handle_single_record(user_id)

        # 从模板批量生成
        elif action == 'template_generate':
            return _handle_template_generate(user_id)

    return render_template('record_entry.html',
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
        templates=templates,
        today=datetime.now(timezone.utc),
    )


def _handle_single_record(user_id):
    """处理单条记录录入"""
    record_type = request.form.get('type')
    category = request.form.get('category')
    amount = request.form.get('amount', type=float)
    description = request.form.get('description', '').strip()
    date_str = request.form.get('date')

    errors = []
    if record_type not in ('income', 'expense'):
        errors.append('请选择收支类型')
    if not category:
        errors.append('请选择分类')
    if not amount or amount <= 0:
        errors.append('请输入有效金额')
    if not date_str:
        errors.append('请选择日期')

    if errors:
        for e in errors:
            flash(e, 'danger')
        return redirect(url_for('record_entry'))

    try:
        record_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        flash('日期格式无效', 'danger')
        return redirect(url_for('record_entry'))

    record = Record(
        user_id=user_id, type=record_type, category=category,
        amount=amount, description=description, date=record_date,
        source='manual'
    )
    db.session.add(record)
    db.session.commit()
    flash('记录添加成功！', 'success')
    return redirect(url_for('record_entry'))


# ==================== 批量账单导入 ====================

@app.route('/record/import', methods=['GET', 'POST'])
@login_required
def import_records():
    """批量导入账单"""
    user_id = session['user_id']

    if request.method == 'POST':
        if 'file' not in request.files:
            flash('请选择要上传的文件', 'danger')
            return redirect(url_for('import_records'))

        file = request.files['file']
        if file.filename == '':
            flash('请选择要上传的文件', 'danger')
            return redirect(url_for('import_records'))

        import_type = request.form.get('import_type', 'auto')
        default_type = request.form.get('default_type', 'expense')
        default_date = request.form.get('default_date', datetime.now(timezone.utc).strftime('%Y-%m-%d'))

        try:
            if file.filename.endswith('.csv'):
                records_data = _parse_csv_file(file)
            elif file.filename.endswith('.xlsx') or file.filename.endswith('.xls'):
                records_data = _parse_excel_file(file)
            else:
                flash('不支持的文件格式，请上传 CSV 或 Excel 文件', 'danger')
                return redirect(url_for('import_records'))

            if not records_data:
                flash('文件中没有可导入的数据', 'warning')
                return redirect(url_for('import_records'))

            success_count = 0
            error_rows = []

            for idx, row in enumerate(records_data, start=2):  # start=2 因为第1行是表头
                try:
                    rec_type = row.get('type', default_type)
                    if import_type == 'auto' and 'type' in row:
                        type_val = str(row['type']).strip()
                        if '收入' in type_val or type_val.lower() == 'income':
                            rec_type = 'income'
                        else:
                            rec_type = 'expense'
                    elif import_type == 'all_income':
                        rec_type = 'income'
                    elif import_type == 'all_expense':
                        rec_type = 'expense'

                    category = str(row.get('category', '其他支出')).strip()
                    amount = float(row.get('amount', 0))
                    description = str(row.get('description', row.get('备注', ''))).strip()
                    date_str = str(row.get('date', default_date)).strip()

                    # 尝试多种日期格式
                    record_date = _parse_date(date_str, default_date)

                    if amount <= 0:
                        error_rows.append(f'第{idx}行: 金额无效')
                        continue

                    record = Record(
                        user_id=user_id, type=rec_type, category=category,
                        amount=amount, description=description, date=record_date,
                        source='import'
                    )
                    db.session.add(record)
                    success_count += 1
                except (ValueError, KeyError) as e:
                    error_rows.append(f'第{idx}行: 数据格式错误 - {str(e)}')
                    continue

            db.session.commit()
            flash(f'成功导入 {success_count} 条记录！', 'success')
            if error_rows:
                flash(f'有 {len(error_rows)} 行导入失败: {"; ".join(error_rows[:5])}{"..." if len(error_rows) > 5 else ""}', 'warning')

        except Exception as e:
            flash(f'导入失败: {str(e)}', 'danger')

        return redirect(url_for('records'))

    return render_template('import_records.html',
        today=datetime.now(timezone.utc),
    )


def _parse_csv_file(file):
    """解析CSV文件"""
    content = file.read().decode('utf-8-sig')
    reader = csv.DictReader(io.StringIO(content))
    return [row for row in reader]


def _parse_excel_file(file):
    """解析Excel文件"""
    try:
        import openpyxl
    except ImportError:
        raise Exception('需要安装 openpyxl 库来支持 Excel 导入: pip install openpyxl')

    wb = openpyxl.load_workbook(file)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    headers = [str(h).strip().lower() if h else '' for h in rows[0]]
    # 映射中文表头到英文
    header_map = {
        '日期': 'date', 'date': 'date',
        '类型': 'type', 'type': 'type',
        '分类': 'category', 'category': 'category',
        '金额': 'amount', 'amount': 'amount',
        '备注': 'description', 'description': 'description',
        '描述': 'description',
    }
    mapped_headers = [header_map.get(h, h) for h in headers]

    result = []
    for row in rows[1:]:
        record = {}
        for i, val in enumerate(row):
            if i < len(mapped_headers):
                record[mapped_headers[i]] = val if val is not None else ''
        result.append(record)
    return result


def _parse_date(date_str, default_date_str):
    """尝试多种日期格式解析"""
    date_formats = ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d', '%m/%d/%Y', '%d/%m/%Y', '%Y%m%d']
    for fmt in date_formats:
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    return datetime.strptime(default_date_str, '%Y-%m-%d').date()


# ==================== 周期收支模板管理 ====================

@app.route('/templates')
@login_required
def template_list():
    """模板列表页"""
    user_id = session['user_id']
    templates = RecordTemplate.query.filter_by(user_id=user_id).order_by(
        RecordTemplate.is_active.desc(), RecordTemplate.created_at.desc()
    ).all()
    return render_template('templates.html', templates=templates,
        expense_categories=EXPENSE_CATEGORIES, income_categories=INCOME_CATEGORIES)


@app.route('/template/add', methods=['POST'])
@login_required
def add_template():
    """添加收支模板"""
    user_id = session['user_id']

    name = request.form.get('name', '').strip()
    rec_type = request.form.get('type')
    category = request.form.get('category')
    amount = request.form.get('amount', type=float)
    description = request.form.get('description', '').strip()
    cycle = request.form.get('cycle', 'monthly')
    cycle_day = request.form.get('cycle_day', 1, type=int)

    errors = []
    if not name:
        errors.append('请输入模板名称')
    if rec_type not in ('income', 'expense'):
        errors.append('请选择收支类型')
    if not category:
        errors.append('请选择分类')
    if not amount or amount <= 0:
        errors.append('请输入有效金额')

    if errors:
        for e in errors:
            flash(e, 'danger')
        return redirect(url_for('record_entry'))

    template = RecordTemplate(
        user_id=user_id, name=name, type=rec_type, category=category,
        amount=amount, description=description, cycle=cycle, cycle_day=cycle_day,
    )
    db.session.add(template)
    db.session.commit()
    flash(f'模板 "{name}" 创建成功！', 'success')
    return redirect(url_for('record_entry'))


@app.route('/template/<int:template_id>/toggle', methods=['POST'])
@login_required
def toggle_template(template_id):
    """启用/停用模板"""
    template = RecordTemplate.query.get_or_404(template_id)
    if template.user_id != session['user_id']:
        return jsonify({'success': False, 'message': '无权操作'}), 403

    template.is_active = not template.is_active
    db.session.commit()
    return redirect(url_for('record_entry'))


@app.route('/template/<int:template_id>/delete', methods=['POST'])
@login_required
def delete_template(template_id):
    """删除模板"""
    template = RecordTemplate.query.get_or_404(template_id)
    if template.user_id != session['user_id']:
        flash('无权操作此模板', 'danger')
        return redirect(url_for('record_entry'))

    db.session.delete(template)
    db.session.commit()
    flash('模板已删除', 'info')
    return redirect(url_for('record_entry'))


@app.route('/template/<int:template_id>/execute', methods=['POST'])
@login_required
def execute_template(template_id):
    """手动执行模板，生成一笔记录"""
    template = RecordTemplate.query.get_or_404(template_id)
    if template.user_id != session['user_id']:
        flash('无权操作此模板', 'danger')
        return redirect(url_for('record_entry'))

    record = Record(
        user_id=session['user_id'], type=template.type,
        category=template.category, amount=template.amount,
        description=template.description,
        date=datetime.now(timezone.utc).date(),
        source='template'
    )
    template.last_executed = datetime.now(timezone.utc).date()
    db.session.add(record)
    db.session.commit()
    flash(f'模板 "{template.name}" 已执行，生成一笔记录！', 'success')
    return redirect(url_for('record_entry'))


def _handle_template_generate(user_id):
    """根据模板批量生成当前周期的记录"""
    today = datetime.now(timezone.utc).date()
    templates = RecordTemplate.query.filter_by(
        user_id=user_id, is_active=True
    ).all()

    generated = 0
    for tpl in templates:
        # 检查是否需要生成（根据周期）
        should_generate = False
        if tpl.last_executed is None:
            should_generate = True
        elif tpl.cycle == 'daily':
            should_generate = tpl.last_executed < today
        elif tpl.cycle == 'weekly':
            should_generate = (today - tpl.last_executed).days >= 7
        elif tpl.cycle == 'monthly':
            should_generate = (
                tpl.last_executed.month != today.month or
                tpl.last_executed.year != today.year
            )
        elif tpl.cycle == 'yearly':
            should_generate = tpl.last_executed.year != today.year

        # 检查 cycle_day
        if should_generate:
            if tpl.cycle == 'monthly' and today.day >= tpl.cycle_day:
                pass
            elif tpl.cycle == 'weekly' and today.weekday() == tpl.cycle_day:
                pass
            elif tpl.cycle == 'daily':
                pass
            elif tpl.cycle == 'yearly':
                pass
            else:
                should_generate = False

        if should_generate:
            record = Record(
                user_id=user_id, type=tpl.type, category=tpl.category,
                amount=tpl.amount, description=tpl.description,
                date=today, source='template'
            )
            tpl.last_executed = today
            db.session.add(record)
            generated += 1

    db.session.commit()
    flash(f'模板批量生成完成，共生成 {generated} 条记录！', 'success')
    return redirect(url_for('record_entry'))

# ==================== 数据可视化模块 ====================

@app.route('/visualization')
@login_required
def visualization():
    """数据可视化页面"""
    return render_template('visualization.html')


@app.route('/api/stats/expense_pie')
@login_required
def api_expense_pie():
    """消费占比饼图数据"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == 'expense',
        Record.date >= start,
        Record.date < end,
    ).all()

    category_totals = {}
    for r in records:
        category_totals[r.category] = category_totals.get(r.category, 0) + r.amount

    total = sum(category_totals.values())
    categories = []
    for name, amount in sorted(category_totals.items(), key=lambda x: x[1], reverse=True):
        pct = round((amount / total * 100), 1) if total > 0 else 0
        categories.append({
            'name': name,
            'amount': round(amount, 2),
            'percentage': pct,
        })

    return jsonify({
        'total': round(total, 2),
        'categories': categories,
    })


@app.route('/api/stats/trend_full')
@login_required
def api_trend_full():
    """近12个月收支趋势（含结余）"""
    user_id = session['user_id']
    today = datetime.now(timezone.utc).date()

    trend = []
    for i in range(11, -1, -1):
        # 计算目标月份
        y, m = today.year, today.month
        m -= i
        while m <= 0:
            m += 12
            y -= 1

        start = datetime(y, m, 1).date()
        if m == 12:
            end = datetime(y + 1, 1, 1).date()
        else:
            end = datetime(y, m + 1, 1).date()

        records = Record.query.filter(
            Record.user_id == user_id,
            Record.date >= start,
            Record.date < end,
        ).all()

        income = sum(r.amount for r in records if r.type == 'income')
        expense = sum(r.amount for r in records if r.type == 'expense')

        trend.append({
            'month': f'{y}-{m:02d}',
            'label': f'{m}月',
            'income': round(income, 2),
            'expense': round(expense, 2),
            'balance': round(income - expense, 2),
        })

    return jsonify(trend)


# ==================== 资产台账模块 ====================

@app.route('/assets')
@login_required
def assets():
    """资产台账页面"""
    user_id = session['user_id']
    user_assets = Asset.query.filter_by(user_id=user_id)\
        .order_by(Asset.asset_type, Asset.updated_at.desc()).all()

    total_assets = sum(a.amount for a in user_assets)
    type_summary = {}
    for a in user_assets:
        type_summary[a.asset_type] = type_summary.get(a.asset_type, 0) + a.amount

    return render_template('assets.html',
        assets=user_assets,
        total_assets=total_assets,
        type_summary=type_summary,
        asset_types=ASSET_TYPES,
    )


@app.route('/api/asset/add', methods=['POST'])
@login_required
def api_asset_add():
    """添加资产"""
    data = request.get_json()
    name = data.get('name', '').strip()
    asset_type = data.get('asset_type', '')
    amount = data.get('amount', 0)
    note = data.get('note', '').strip()

    if not name:
        return jsonify({'success': False, 'error': '请输入资产名称'}), 400
    if asset_type not in ASSET_TYPES:
        return jsonify({'success': False, 'error': '无效的资产类型'}), 400
    if amount < 0:
        return jsonify({'success': False, 'error': '金额不能为负数'}), 400

    asset = Asset(
        user_id=session['user_id'],
        name=name,
        asset_type=asset_type,
        amount=amount,
        note=note,
    )
    db.session.add(asset)
    db.session.commit()
    return jsonify({'success': True, 'message': '资产添加成功'})


@app.route('/api/asset/<int:asset_id>/update', methods=['POST'])
@login_required
def api_asset_update(asset_id):
    """更新资产"""
    asset = Asset.query.get_or_404(asset_id)
    if asset.user_id != session['user_id']:
        return jsonify({'success': False, 'error': '无权操作'}), 403

    data = request.get_json()
    name = data.get('name', '').strip()
    asset_type = data.get('asset_type', '')
    amount = data.get('amount', 0)
    note = data.get('note', '').strip()

    if not name:
        return jsonify({'success': False, 'error': '请输入资产名称'}), 400
    if amount < 0:
        return jsonify({'success': False, 'error': '金额不能为负数'}), 400

    asset.name = name
    asset.asset_type = asset_type
    asset.amount = amount
    asset.note = note
    db.session.commit()
    return jsonify({'success': True, 'message': '资产更新成功'})


@app.route('/api/asset/<int:asset_id>/delete', methods=['POST'])
@login_required
def api_asset_delete(asset_id):
    """删除资产"""
    asset = Asset.query.get_or_404(asset_id)
    if asset.user_id != session['user_id']:
        return jsonify({'success': False, 'error': '无权操作'}), 403

    db.session.delete(asset)
    db.session.commit()
    return jsonify({'success': True, 'message': '资产已删除'})


# ==================== 数据检索模块 ====================

@app.route('/search')
@login_required
def search_page():
    """数据检索页面"""
    return render_template('search.html')


@app.route('/api/search')
@login_required
def api_search():
    """高级搜索 API"""
    user_id = session['user_id']
    page = request.args.get('page', 1, type=int)
    per_page = 20

    query = Record.query.filter_by(user_id=user_id)

    # 关键字搜索（备注 + 分类）
    keyword = request.args.get('keyword', '').strip()
    if keyword:
        query = query.filter(
            db.or_(
                Record.description.contains(keyword),
                Record.category.contains(keyword),
            )
        )

    # 类型筛选
    rec_type = request.args.get('type', '')
    if rec_type in ('income', 'expense'):
        query = query.filter_by(type=rec_type)

    # 分类筛选（多选，逗号分隔）
    categories = request.args.get('categories', '')
    if categories:
        cat_list = [c.strip() for c in categories.split(',') if c.strip()]
        if cat_list:
            query = query.filter(Record.category.in_(cat_list))

    # 日期范围
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    if date_from:
        try:
            query = query.filter(Record.date >= datetime.strptime(date_from, '%Y-%m-%d').date())
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Record.date <= datetime.strptime(date_to, '%Y-%m-%d').date())
        except ValueError:
            pass

    # 金额范围
    amount_min = request.args.get('amount_min', '')
    amount_max = request.args.get('amount_max', '')
    if amount_min:
        try:
            query = query.filter(Record.amount >= float(amount_min))
        except ValueError:
            pass
    if amount_max:
        try:
            query = query.filter(Record.amount <= float(amount_max))
        except ValueError:
            pass

    # 排序
    sort_by = request.args.get('sort_by', 'date_desc')
    sort_map = {
        'date_desc': Record.date.desc(),
        'date_asc': Record.date.asc(),
        'amount_desc': Record.amount.desc(),
        'amount_asc': Record.amount.asc(),
    }
    order = sort_map.get(sort_by, Record.date.desc())

    # 分页
    pagination = query.order_by(order, Record.created_at.desc())\
        .paginate(page=page, per_page=per_page, error_out=False)

    records = pagination.items

    # 统计汇总
    total_income = sum(r.amount for r in records if r.type == 'income')
    total_expense = sum(r.amount for r in records if r.type == 'expense')

    return jsonify({
        'records': [r.to_dict() for r in records],
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'has_prev': pagination.has_prev,
        'has_next': pagination.has_next,
        'total_income': round(total_income, 2),
        'total_expense': round(total_expense, 2),
    })


# ==================== PDF 导出模块 ====================

@app.route('/export/pdf')
@login_required
def export_pdf():
    """导出账单为 PDF"""
    user_id = session['user_id']
    month = request.args.get('month', '')
    rec_type = request.args.get('type', '')

    query = Record.query.filter_by(user_id=user_id)

    if month:
        try:
            year, month_num = month.split('-')
            start = datetime(int(year), int(month_num), 1).date()
            if int(month_num) == 12:
                end = datetime(int(year) + 1, 1, 1).date()
            else:
                end = datetime(int(year), int(month_num) + 1, 1).date()
            query = query.filter(Record.date >= start, Record.date < end)
        except (ValueError, IndexError):
            pass

    if rec_type in ('income', 'expense'):
        query = query.filter_by(type=rec_type)

    records = query.order_by(Record.date.desc()).all()

    # 使用 reportlab 生成 PDF
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import (
            SimpleDocTemplate, Table, TableStyle, Paragraph,
            Spacer, HRFlowable
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import tempfile
    except ImportError:
        return jsonify({'error': 'PDF 导出需要安装 reportlab 库: pip install reportlab'}), 500

    buf = io.BytesIO()

    # 尝试注册中文字体
    chinese_font_available = False
    chinese_font_paths = [
        'C:/Windows/Fonts/msyh.ttc',      # 微软雅黑
        'C:/Windows/Fonts/simsun.ttc',    # 宋体
        'C:/Windows/Fonts/simhei.ttf',    # 黑体
    ]
    for font_path in chinese_font_paths:
        if os.path.exists(font_path):
            try:
                pdfmetrics.registerFont(TTFont('ChineseFont', font_path))
                chinese_font_available = True
                break
            except Exception:
                continue

    font_name = 'ChineseFont' if chinese_font_available else 'Helvetica'

    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        topMargin=20*mm, bottomMargin=20*mm,
        leftMargin=15*mm, rightMargin=15*mm,
        title='账单明细报表',
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'ChTitle', parent=styles['Title'],
        fontName=font_name, fontSize=18, spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        'ChSubtitle', parent=styles['Normal'],
        fontName=font_name, fontSize=10, textColor=colors.HexColor('#666666'),
        spaceAfter=12,
    )
    cell_style = ParagraphStyle(
        'ChCell', parent=styles['Normal'],
        fontName=font_name, fontSize=9, leading=14,
    )

    story = []

    # 标题
    story.append(Paragraph('个人财务账单明细报表', title_style))
    user = User.query.get(user_id)
    story.append(Paragraph(
        f'用户: {user.username}  |  导出时间: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}',
        subtitle_style,
    ))

    if month:
        story.append(Paragraph(f'月份: {month}', subtitle_style))
    if rec_type:
        story.append(Paragraph(f'类型: {"收入" if rec_type == "income" else "支出"}', subtitle_style))

    story.append(Spacer(1, 8*mm))

    # 汇总
    total_income = sum(r.amount for r in records if r.type == 'income')
    total_expense = sum(r.amount for r in records if r.type == 'expense')

    summary_data = [
        ['收入合计', f'¥{total_income:,.2f}'],
        ['支出合计', f'¥{total_expense:,.2f}'],
        ['结余', f'¥{total_income - total_expense:,.2f}'],
    ]
    summary_table = Table(summary_data, colWidths=[60*mm, 80*mm])
    summary_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font_name),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f1f5f9')),
        ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#1e293b')),
        ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 6*mm))

    # 明细表格
    headers = ['日期', '类型', '分类', '金额', '备注']
    header_row = [Paragraph(f'<b>{h}</b>', cell_style) for h in headers]
    table_data = [header_row]

    for r in records:
        type_text = '收入' if r.type == 'income' else '支出'
        amount_text = f'¥{r.amount:,.2f}'
        row = [
            Paragraph(r.date.strftime('%Y-%m-%d'), cell_style),
            Paragraph(type_text, cell_style),
            Paragraph(r.category, cell_style),
            Paragraph(amount_text, cell_style),
            Paragraph(r.description or '-', cell_style),
        ]
        table_data.append(row)

    col_widths = [25*mm, 18*mm, 30*mm, 28*mm, 64*mm]
    detail_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    detail_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font_name),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#6366f1')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (3, 0), (3, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(detail_table)

    doc.build(story)
    buf.seek(0)

    response = make_response(buf.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = \
        f'attachment; filename=finance_report_{datetime.now(timezone.utc).strftime("%Y%m%d")}.pdf'
    return response


# ==================== 收支分类分析模块 ====================

@app.route('/analytics')
@login_required
def analytics():
    """分类分析页面"""
    user_id = session['user_id']
    now = datetime.now(timezone.utc)
    current_month = now.strftime('%Y-%m')
    return render_template('analytics.html',
        current_month=current_month,
        expense_categories=EXPENSE_CATEGORIES,
        income_categories=INCOME_CATEGORIES,
    )


@app.route('/api/analytics/category_breakdown')
@login_required
def api_category_breakdown():
    """分类详细拆解 - 含占比、排名、笔数、平均金额"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))
    rec_type = request.args.get('type', 'expense')  # expense / income

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == rec_type,
        Record.date >= start,
        Record.date < end,
    ).all()

    # 按分类聚合
    category_stats = {}
    for r in records:
        cat = r.category
        if cat not in category_stats:
            category_stats[cat] = {
                'category': cat,
                'total': 0,
                'count': 0,
                'amounts': [],
            }
        category_stats[cat]['total'] += r.amount
        category_stats[cat]['count'] += 1
        category_stats[cat]['amounts'].append(r.amount)

    total_amount = sum(s['total'] for s in category_stats.values())
    total_count = sum(s['count'] for s in category_stats.values())

    result = []
    for cat, stats in sorted(category_stats.items(), key=lambda x: x[1]['total'], reverse=True):
        avg = stats['total'] / stats['count']
        pct = (stats['total'] / total_amount * 100) if total_amount > 0 else 0
        result.append({
            'category': cat,
            'total': round(stats['total'], 2),
            'count': stats['count'],
            'average': round(avg, 2),
            'percentage': round(pct, 1),
            'min': round(min(stats['amounts']), 2),
            'max': round(max(stats['amounts']), 2),
        })

    return jsonify({
        'month': month,
        'type': rec_type,
        'total_amount': round(total_amount, 2),
        'total_count': total_count,
        'categories': result,
    })


@app.route('/api/analytics/monthly_compare')
@login_required
def api_monthly_compare():
    """月度环比分析 - 对比本月与上月的分类变化"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))
    rec_type = request.args.get('type', 'expense')

    try:
        year, month_num = month.split('-')
        y, m = int(year), int(month_num)
        start = datetime(y, m, 1).date()
        if m == 12:
            end = datetime(y + 1, 1, 1).date()
            prev_start = datetime(y, m - 1, 1).date() if m > 1 else datetime(y - 1, 12, 1).date()
            prev_end = datetime(y, m, 1).date()
        else:
            end = datetime(y, m + 1, 1).date()
            if m == 1:
                prev_start = datetime(y - 1, 12, 1).date()
                prev_end = datetime(y, 1, 1).date()
            else:
                prev_start = datetime(y, m - 1, 1).date()
                prev_end = datetime(y, m, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    # 本月数据
    curr_records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == rec_type,
        Record.date >= start,
        Record.date < end,
    ).all()

    # 上月数据
    prev_records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == rec_type,
        Record.date >= prev_start,
        Record.date < prev_end,
    ).all()

    # 聚合本月
    curr_by_cat = {}
    for r in curr_records:
        curr_by_cat[r.category] = curr_by_cat.get(r.category, 0) + r.amount

    # 聚合上月
    prev_by_cat = {}
    for r in prev_records:
        prev_by_cat[r.category] = prev_by_cat.get(r.category, 0) + r.amount

    all_categories = set(list(curr_by_cat.keys()) + list(prev_by_cat.keys()))

    curr_total = sum(curr_by_cat.values())
    prev_total = sum(prev_by_cat.values())

    compare = []
    for cat in sorted(all_categories, key=lambda c: curr_by_cat.get(c, 0), reverse=True):
        curr_amt = curr_by_cat.get(cat, 0)
        prev_amt = prev_by_cat.get(cat, 0)
        change = curr_amt - prev_amt
        change_pct = ((curr_amt - prev_amt) / prev_amt * 100) if prev_amt > 0 else (100 if curr_amt > 0 else 0)
        compare.append({
            'category': cat,
            'current': round(curr_amt, 2),
            'previous': round(prev_amt, 2),
            'change': round(change, 2),
            'change_pct': round(change_pct, 1),
        })

    total_change = curr_total - prev_total
    total_change_pct = ((curr_total - prev_total) / prev_total * 100) if prev_total > 0 else 0

    return jsonify({
        'month': month,
        'type': rec_type,
        'current_total': round(curr_total, 2),
        'previous_total': round(prev_total, 2),
        'total_change': round(total_change, 2),
        'total_change_pct': round(total_change_pct, 1),
        'categories': compare,
    })


@app.route('/api/analytics/distribution')
@login_required
def api_distribution():
    """支出分布分析 - 按金额区间统计"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == 'expense',
        Record.date >= start,
        Record.date < end,
    ).all()

    # 金额区间划分
    brackets = [
        {'label': '0-50元', 'min': 0, 'max': 50},
        {'label': '50-100元', 'min': 50, 'max': 100},
        {'label': '100-200元', 'min': 100, 'max': 200},
        {'label': '200-500元', 'min': 200, 'max': 500},
        {'label': '500-1000元', 'min': 500, 'max': 1000},
        {'label': '1000元以上', 'min': 1000, 'max': float('inf')},
    ]

    distribution = []
    for bracket in brackets:
        matching = [r for r in records if bracket['min'] <= r.amount < bracket['max']]
        total = sum(r.amount for r in matching)
        distribution.append({
            'label': bracket['label'],
            'count': len(matching),
            'total': round(total, 2),
        })

    total_count = sum(d['count'] for d in distribution)
    for d in distribution:
        d['percentage'] = round((d['count'] / total_count * 100), 1) if total_count > 0 else 0

    return jsonify({
        'month': month,
        'total_count': total_count,
        'distribution': distribution,
    })


@app.route('/api/analytics/top_records')
@login_required
def api_top_records():
    """排行榜 - 最大单笔支出/收入"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))
    rec_type = request.args.get('type', 'expense')
    limit = request.args.get('limit', 10, type=int)

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == rec_type,
        Record.date >= start,
        Record.date < end,
    ).order_by(Record.amount.desc()).limit(limit).all()

    return jsonify({
        'month': month,
        'type': rec_type,
        'records': [r.to_dict() for r in records],
    })


@app.route('/api/analytics/tag_analysis')
@login_required
def api_tag_analysis():
    """智能标签归类 - 对描述进行关键词匹配生成消费标签"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

    try:
        year, month_num = month.split('-')
        start = datetime(int(year), int(month_num), 1).date()
        if int(month_num) == 12:
            end = datetime(int(year) + 1, 1, 1).date()
        else:
            end = datetime(int(year), int(month_num) + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.date >= start,
        Record.date < end,
    ).all()

    # 智能标签关键词库
    tag_rules = {
        '外卖': ['外卖', '饿了么', '美团', '配送', '外送'],
        '聚餐': ['聚餐', '聚会', '请客', 'AA', '吃饭'],
        '咖啡奶茶': ['咖啡', '奶茶', '茶', '星巴克', '瑞幸', '喜茶', '奈雪', '蜜雪', 'coco', '一点点'],
        '零食': ['零食', '水果', '超市', '便利店', '罗森', '全家', '711'],
        '通勤': ['地铁', '公交', '打车', '滴滴', '出租车', '共享单车', '哈啰', '美团单车'],
        '加油': ['加油', '汽油', '充电', '停车', 'etc', '高速'],
        '网购': ['淘宝', '京东', '拼多多', '天猫', '快递', '网购'],
        '电子产品': ['手机', '电脑', '耳机', '充电器', '数据线', '平板', '数码'],
        '服饰': ['衣服', '鞋子', 'T恤', '裤子', '裙子', '帽', '包', '穿搭'],
        '护肤美妆': ['护肤', '化妆', '面膜', '口红', '粉底', '香水', '防晒'],
        '住房': ['房租', '房贷', '物业', '水电', '燃气', '暖气'],
        '医疗': ['医院', '药', '挂号', '体检', '诊所', '牙科'],
        '学习': ['书', '课程', '培训', '考试', '报名', '文具'],
        '娱乐': ['电影', 'KTV', '游戏', '充值', '会员', '视频', '音乐', '旅游'],
        '通讯': ['话费', '流量', '宽带', 'wifi'],
        '人情': ['红包', '礼金', '结婚', '生日', '礼物', '份子'],
        '薪资': ['工资', '薪水', '薪资', '薪酬'],
        '奖金': ['奖金', '年终奖', '绩效'],
        '理财': ['基金', '股票', '理财', '利息', '分红', '收益'],
        '兼职': ['兼职', '副业', '外包', '私活', '稿费'],
    }

    # 按标签聚合
    tag_stats = {}
    untagged_records = []

    for r in records:
        desc = (r.description or '') + r.category
        matched = False
        for tag, keywords in tag_rules.items():
            if any(kw in desc for kw in keywords):
                if tag not in tag_stats:
                    tag_stats[tag] = {'tag': tag, 'total': 0, 'count': 0, 'types': {}}
                tag_stats[tag]['total'] += r.amount
                tag_stats[tag]['count'] += 1
                tag_stats[tag]['types'][r.type] = tag_stats[tag]['types'].get(r.type, 0) + r.amount
                matched = True
                break
        if not matched:
            untagged_records.append(r)

    # 未归类的按原分类聚合
    uncategorized = {}
    for r in untagged_records:
        key = r.category
        if key not in uncategorized:
            uncategorized[key] = {'tag': key, 'total': 0, 'count': 0, 'types': {}}
        uncategorized[key]['total'] += r.amount
        uncategorized[key]['count'] += 1
        uncategorized[key]['types'][r.type] = uncategorized[key]['types'].get(r.type, 0) + r.amount

    # 合并结果
    all_tags = sorted(
        list(tag_stats.values()),
        key=lambda x: x['total'],
        reverse=True
    )
    other_tags = sorted(
        list(uncategorized.values()),
        key=lambda x: x['total'],
        reverse=True
    )

    grand_total = sum(t['total'] for t in all_tags + other_tags)

    for t in all_tags + other_tags:
        t['total'] = round(t['total'], 2)
        t['percentage'] = round((t['total'] / grand_total * 100), 1) if grand_total > 0 else 0
        t['types'] = {k: round(v, 2) for k, v in t['types'].items()}

    return jsonify({
        'month': month,
        'grand_total': round(grand_total, 2),
        'tagged_count': sum(t['count'] for t in all_tags),
        'untagged_count': len(untagged_records),
        'tags': all_tags,
        'uncategorized': other_tags,
    })


@app.route('/api/analytics/summary_stats')
@login_required
def api_summary_stats():
    """综合分析摘要 - 日平均、最高消费日、最高消费类别等"""
    user_id = session['user_id']
    month = request.args.get('month', datetime.now(timezone.utc).strftime('%Y-%m'))

    try:
        year, month_num = month.split('-')
        y, m = int(year), int(month_num)
        start = datetime(y, m, 1).date()
        if m == 12:
            end = datetime(y + 1, 1, 1).date()
        else:
            end = datetime(y, m + 1, 1).date()
    except (ValueError, IndexError):
        return jsonify({'error': '无效的月份格式'}), 400

    records = Record.query.filter(
        Record.user_id == user_id,
        Record.date >= start,
        Record.date < end,
    ).all()

    import calendar
    days_passed = min(datetime.now(timezone.utc).date().day, calendar.monthrange(y, m)[1])

    expenses = [r for r in records if r.type == 'expense']
    incomes = [r for r in records if r.type == 'income']

    total_expense = sum(r.amount for r in expenses)
    total_income = sum(r.amount for r in incomes)
    daily_avg_expense = total_expense / days_passed if days_passed > 0 else 0

    # 最高消费日
    daily_expense = {}
    for r in expenses:
        d = r.date.day
        daily_expense[d] = daily_expense.get(d, 0) + r.amount
    peak_day = max(daily_expense, key=daily_expense.get) if daily_expense else None
    peak_day_amount = daily_expense.get(peak_day, 0) if peak_day else 0

    # 最高消费类别
    cat_expense = {}
    for r in expenses:
        cat_expense[r.category] = cat_expense.get(r.category, 0) + r.amount
    top_category = max(cat_expense, key=cat_expense.get) if cat_expense else None

    # 笔数统计
    expense_count = len(expenses)
    income_count = len(incomes)

    # 消费频次（有消费的天数 / 已过天数）
    active_days = len(set(r.date.day for r in expenses))
    frequency_rate = round((active_days / days_passed * 100), 1) if days_passed > 0 else 0

    return jsonify({
        'month': month,
        'total_expense': round(total_expense, 2),
        'total_income': round(total_income, 2),
        'daily_avg_expense': round(daily_avg_expense, 2),
        'expense_count': expense_count,
        'income_count': income_count,
        'peak_day': peak_day,
        'peak_day_amount': round(peak_day_amount, 2),
        'top_category': top_category,
        'top_category_amount': round(cat_expense.get(top_category, 0), 2) if top_category else 0,
        'active_days': active_days,
        'days_passed': days_passed,
        'frequency_rate': frequency_rate,
    })


# ==================== 预算预警模块 ====================

def _get_month_range(year, month):
    """获取月份起止日期"""
    start = datetime(year, month, 1).date()
    if month == 12:
        end = datetime(year + 1, 1, 1).date()
    else:
        end = datetime(year, month + 1, 1).date()
    return start, end


def _compute_budget_status(user_id, year, month):
    """计算预算执行状态 - 供其他页面复用"""
    import json
    budget = Budget.query.filter_by(
        user_id=user_id, year=year, month=month
    ).first()

    # 如果当月没有预算，尝试取全局默认（month=0）
    if not budget:
        budget = Budget.query.filter_by(user_id=user_id, year=year, month=0).first()

    if not budget or (budget.total_budget == 0 and not budget.get_category_budgets()):
        return None  # 没有配置预算

    start, end = _get_month_range(year, month)
    records = Record.query.filter(
        Record.user_id == user_id,
        Record.type == 'expense',
        Record.date >= start,
        Record.date < end,
    ).all()

    total_spent = sum(r.amount for r in records)
    total_budget = budget.total_budget

    # 分类预算执行
    cat_budgets = budget.get_category_budgets()
    cat_spent = {}
    for r in records:
        cat_spent[r.category] = cat_spent.get(r.category, 0) + r.amount

    category_status = []
    for cat, cat_budget in cat_budgets.items():
        spent = cat_spent.get(cat, 0)
        pct = round((spent / cat_budget * 100), 1) if cat_budget > 0 else 0
        category_status.append({
            'category': cat,
            'budget': cat_budget,
            'spent': round(spent, 2),
            'remaining': round(cat_budget - spent, 2),
            'percentage': pct,
            'status': 'over' if spent > cat_budget else ('warning' if pct >= budget.alert_threshold else 'normal'),
        })
    category_status.sort(key=lambda x: x['percentage'], reverse=True)

    # 总预算状态
    total_pct = round((total_spent / total_budget * 100), 1) if total_budget > 0 else 0
    total_status = {
        'total_budget': total_budget,
        'total_spent': round(total_spent, 2),
        'remaining': round(total_budget - total_spent, 2),
        'percentage': total_pct,
        'status': 'over' if total_spent > total_budget else ('warning' if total_pct >= budget.alert_threshold else 'normal'),
    }

    # 超支分类
    over_categories = [c for c in category_status if c['status'] == 'over']
    warning_categories = [c for c in category_status if c['status'] == 'warning']

    return {
        'budget_id': budget.id,
        'year': year,
        'month': month,
        'alert_enabled': budget.alert_enabled,
        'alert_threshold': budget.alert_threshold,
        'total_status': total_status,
        'category_status': category_status,
        'over_count': len(over_categories),
        'warning_count': len(warning_categories),
        'has_alert': budget.alert_enabled and (over_categories or warning_categories or total_status['status'] != 'normal'),
    }


@app.route('/budget')
@login_required
def budget_page():
    """预算管理页面"""
    user_id = session['user_id']
    now = datetime.now(timezone.utc)
    year = request.args.get('year', now.year, type=int)
    month = request.args.get('month', now.month, type=int)

    # 获取或创建预算
    budget = Budget.query.filter_by(user_id=user_id, year=year, month=month).first()
    cat_budgets = budget.get_category_budgets() if budget else {}

    # 计算预算执行状态
    status = _compute_budget_status(user_id, year, month)

    return render_template('budget.html',
        year=year,
        month=month,
        current_year=now.year,
        current_month=now.month,
        budget=budget,
        cat_budgets=cat_budgets,
        status=status,
        expense_categories=EXPENSE_CATEGORIES,
    )


@app.route('/api/budget/save', methods=['POST'])
@login_required
def api_budget_save():
    """保存预算配置"""
    user_id = session['user_id']
    data = request.get_json()

    year = data.get('year', datetime.now(timezone.utc).year)
    month = data.get('month', datetime.now(timezone.utc).month)
    total_budget = float(data.get('total_budget', 0))
    category_budgets = data.get('category_budgets', {})
    alert_enabled = data.get('alert_enabled', True)
    alert_threshold = float(data.get('alert_threshold', 80))

    # 验证
    if total_budget < 0:
        return jsonify({'success': False, 'message': '总预算不能为负数'}), 400
    if alert_threshold < 10 or alert_threshold > 100:
        return jsonify({'success': False, 'message': '预警阈值需在10-100之间'}), 400

    budget = Budget.query.filter_by(user_id=user_id, year=year, month=month).first()
    if not budget:
        budget = Budget(user_id=user_id, year=year, month=month)
        db.session.add(budget)

    budget.total_budget = total_budget
    budget.set_category_budgets(category_budgets)
    budget.alert_enabled = alert_enabled
    budget.alert_threshold = alert_threshold

    db.session.commit()
    return jsonify({'success': True, 'message': '预算保存成功'})


@app.route('/api/budget/status')
@login_required
def api_budget_status():
    """获取预算执行状态"""
    user_id = session['user_id']
    year = request.args.get('year', datetime.now(timezone.utc).year, type=int)
    month = request.args.get('month', datetime.now(timezone.utc).month, type=int)

    status = _compute_budget_status(user_id, year, month)
    if status is None:
        return jsonify({'configured': False})
    status['configured'] = True
    return jsonify(status)


@app.route('/api/budget/copy_from', methods=['POST'])
@login_required
def api_budget_copy():
    """从上月复制预算"""
    user_id = session['user_id']
    data = request.get_json()
    year = data.get('year', datetime.now(timezone.utc).year)
    month = data.get('month', datetime.now(timezone.utc).month)

    # 计算上月
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1

    prev_budget = Budget.query.filter_by(user_id=user_id, year=prev_year, month=prev_month).first()
    if not prev_budget:
        return jsonify({'success': False, 'message': '上月没有预算配置'}), 404

    # 创建或更新当月预算
    budget = Budget.query.filter_by(user_id=user_id, year=year, month=month).first()
    if not budget:
        budget = Budget(user_id=user_id, year=year, month=month)
        db.session.add(budget)

    budget.total_budget = prev_budget.total_budget
    budget.set_category_budgets(prev_budget.get_category_budgets())
    budget.alert_enabled = prev_budget.alert_enabled
    budget.alert_threshold = prev_budget.alert_threshold

    db.session.commit()
    return jsonify({'success': True, 'message': '已从上月复制预算'})


@app.route('/api/budget/alert_check')
@login_required
def api_budget_alert():
    """看板用 - 快速检查是否有预算预警"""
    user_id = session['user_id']
    now = datetime.now(timezone.utc)
    status = _compute_budget_status(user_id, now.year, now.month)
    if status is None:
        return jsonify({'configured': False})
    return jsonify({
        'configured': True,
        'has_alert': status['has_alert'],
        'total_status': status['total_status'],
        'over_count': status['over_count'],
        'warning_count': status['warning_count'],
        'over_categories': [c['category'] for c in status['category_status'] if c['status'] == 'over'],
        'warning_categories': [c['category'] for c in status['category_status'] if c['status'] == 'warning'],
    })


@app.route('/export/csv')
@login_required
def export_csv():
    """导出数据为CSV（支持搜索参数筛选）"""
    user_id = session['user_id']
    query = Record.query.filter_by(user_id=user_id)

    # 支持搜索参数
    keyword = request.args.get('keyword', '').strip()
    rec_type = request.args.get('type', '')
    categories = request.args.get('categories', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    amount_min = request.args.get('amount_min', '')
    amount_max = request.args.get('amount_max', '')

    if keyword:
        query = query.filter(
            db.or_(
                Record.description.contains(keyword),
                Record.category.contains(keyword),
            )
        )
    if rec_type in ('income', 'expense'):
        query = query.filter_by(type=rec_type)
    if categories:
        cat_list = [c.strip() for c in categories.split(',') if c.strip()]
        if cat_list:
            query = query.filter(Record.category.in_(cat_list))
    if date_from:
        try:
            query = query.filter(Record.date >= datetime.strptime(date_from, '%Y-%m-%d').date())
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Record.date <= datetime.strptime(date_to, '%Y-%m-%d').date())
        except ValueError:
            pass
    if amount_min:
        try:
            query = query.filter(Record.amount >= float(amount_min))
        except ValueError:
            pass
    if amount_max:
        try:
            query = query.filter(Record.amount <= float(amount_max))
        except ValueError:
            pass

    records = query.order_by(Record.date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['日期', '类型', '分类', '金额', '备注'])
    for r in records:
        writer.writerow([
            r.date.strftime('%Y-%m-%d'),
            '收入' if r.type == 'income' else '支出',
            r.category,
            r.amount,
            r.description or '',
        ])

    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'text/csv; charset=utf-8-sig'
    response.headers['Content-Disposition'] = \
        f'attachment; filename=finance_{datetime.now(timezone.utc).strftime("%Y%m%d")}.csv'
    return response


# ==================== 应用启动 ====================

def init_db():
    """初始化数据库和示例数据"""
    with app.app_context():
        db.create_all()
        # 如果没有任何用户，创建演示账号
        if not User.query.first():
            demo = User(username='demo', email='demo@example.com')
            demo.set_password('demo123')
            db.session.add(demo)
            db.session.commit()

            # 添加示例数据
            sample_records = [
                Record(user_id=demo.id, type='income', category='工资薪酬',
                       amount=15000, description='6月工资', date=datetime(2026, 7, 1).date()),
                Record(user_id=demo.id, type='expense', category='餐饮美食',
                       amount=35, description='午餐外卖', date=datetime(2026, 7, 2).date()),
                Record(user_id=demo.id, type='expense', category='交通出行',
                       amount=200, description='地铁充值', date=datetime(2026, 7, 3).date()),
                Record(user_id=demo.id, type='expense', category='购物消费',
                       amount=599, description='蓝牙耳机', date=datetime(2026, 7, 4).date()),
                Record(user_id=demo.id, type='expense', category='休闲娱乐',
                       amount=120, description='电影票', date=datetime(2026, 7, 5).date()),
                Record(user_id=demo.id, type='expense', category='餐饮美食',
                       amount=28, description='早餐', date=datetime(2026, 7, 6).date()),
                Record(user_id=demo.id, type='expense', category='生活日用',
                       amount=89, description='超市购物', date=datetime(2026, 7, 7).date()),
                Record(user_id=demo.id, type='income', category='兼职副业',
                       amount=2000, description='周末兼职', date=datetime(2026, 7, 5).date()),
                Record(user_id=demo.id, type='expense', category='通讯网络',
                       amount=99, description='手机话费', date=datetime(2026, 7, 3).date()),
                Record(user_id=demo.id, type='expense', category='服饰美容',
                       amount=350, description='T恤', date=datetime(2026, 7, 6).date()),
            ]
            for r in sample_records:
                db.session.add(r)
            db.session.commit()
            print('[INFO] 已创建演示账号 (demo / demo123) 及示例数据')


if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
