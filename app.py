# app.py — основное приложение Flask
# Запуск: python app.py

import os
import json
import csv
import io
from datetime import datetime, timedelta

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, Response
)
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv
from functools import wraps

# --- 1. Загрузка переменных окружения ---
load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# --- 2. Настройка Flask ---
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')

# Путь к БД: если в .env указан относительный — делаем абсолютным
db_url = os.getenv('DATABASE_URL', 'sqlite:///instance/app.db')
if db_url.startswith('sqlite:///') and not db_url.startswith('sqlite:////'):
    rel_path = db_url.replace('sqlite:///', '')
    abs_path = os.path.join(BASE_DIR, rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    db_url = 'sqlite:///' + abs_path
app.config['SQLALCHEMY_DATABASE_URI'] = db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Делаем timedelta доступным в шаблонах (используется в participant_calendar.html)
app.jinja_env.globals['timedelta'] = timedelta

# --- 3. Константы ---
TAGS = [
    'Психолого-педагогическое сопровождение',
    'Экспертиза образовательной среды',
    'Консультирование (педагоги, родители, администрация)',
    'Коррекционно-развивающая работа',
    'Психологическая диагностика',
    'Психологическое просвещение',
    'Профилактика (работа с группой риска)',
    'Сопровождение обучающихся с ОВЗ',
    'Профилактика нарушений поведения',
    'Межведомственное взаимодействие',
]

ROLES = ('participant', 'leader', 'operator')
SESSION_TYPES = ('webinar', 'supervision', 'consultation')
METHOD_TYPES = ('diagnostic', 'correction', 'prevention', 'education', 'consultation', 'expertise')

# --- 4. Модели БД ---

class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    role = db.Column(db.String(20), nullable=False)
    wave = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Request(db.Model):
    __tablename__ = 'requests'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    tag = db.Column(db.String(80), nullable=False)
    text = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='new')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    first_response_at = db.Column(db.DateTime, nullable=True)
    resolved_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', backref='requests')


class Session(db.Model):
    __tablename__ = 'sessions'
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(30), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    scheduled_at = db.Column(db.DateTime, nullable=False)
    duration_min = db.Column(db.Integer, nullable=False, default=60)
    max_participants = db.Column(db.Integer, nullable=True)


class Registration(db.Model):
    __tablename__ = 'registrations'
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('sessions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    attended = db.Column(db.Boolean, nullable=False, default=False)
    registered_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('session_id', 'user_id', name='uq_reg_session_user'),)

    session = db.relationship('Session', backref='registrations')
    user = db.relationship('User', backref='registrations')


class Feedback(db.Model):
    __tablename__ = 'feedback'
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('sessions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    useful = db.Column(db.Boolean, nullable=False)
    took = db.Column(db.String(20), nullable=False)
    submitted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('session_id', 'user_id', name='uq_fb_session_user'),)

    session = db.relationship('Session', backref='feedback')
    user = db.relationship('User', backref='feedback')


class Event(db.Model):
    __tablename__ = 'events'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False)
    payload = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Method(db.Model):
    __tablename__ = 'methods'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    tag = db.Column(db.String(80), nullable=False)
    method_type = db.Column(db.String(30), nullable=True)
    description = db.Column(db.Text, nullable=True)
    target_audience = db.Column(db.String(100), nullable=True)
    source = db.Column(db.String(200), nullable=True)
    link = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='published')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    author = db.relationship('User', backref='methods')


# --- 5. Вспомогательные функции ---

def log_event(event_type, payload=None):
    """Записать событие в журнал events. Коммит делает вызывающий код."""
    ev = Event(
        user_id=session.get('user_id'),
        event_type=event_type,
        payload=json.dumps(payload, ensure_ascii=False) if payload else None,
    )
    db.session.add(ev)


def login_required(f):
    """Проверка, что пользователь залогинен."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get('user_id'):
            flash('Пожалуйста, войдите по коду.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapper


def role_required(*roles):
    """Проверка роли. Использование: @role_required('leader')"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if not session.get('user_id'):
                return redirect(url_for('login'))
            if session.get('role') not in roles:
                flash('Доступ запрещён для вашей роли.', 'danger')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return wrapper
    return decorator


# --- 6. Маршруты ---

@app.route('/')
def index():
    if not session.get('user_id'):
        return redirect(url_for('login'))
    role = session.get('role')
    if role == 'participant':
        return redirect(url_for('participant_home'))
    if role == 'leader':
        return redirect(url_for('leader_home'))
    if role == 'operator':
        return redirect(url_for('operator_home'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        code = (request.form.get('code') or '').strip().upper()
        if not code:
            flash('Введите код.', 'warning')
            return redirect(url_for('login'))
        user = User.query.filter_by(code=code).first()
        if not user:
            flash('Код не найден. Обратитесь к оператору.', 'danger')
            return redirect(url_for('login'))
        session['user_id'] = user.id
        session['code'] = user.code
        session['role'] = user.role
        log_event('login')
        db.session.commit()
        flash(f'Вы вошли как {user.code} ({user.role}).', 'success')
        return redirect(url_for('index'))
    return render_template('login.html')


@app.route('/logout')
def logout():
    if session.get('user_id'):
        log_event('logout')
        db.session.commit()
    session.clear()
    flash('Вы вышли из системы.', 'info')
    return redirect(url_for('login'))


# ---------- Кабинет участника ----------

@app.route('/participant')
@role_required('participant')
def participant_home():
    return render_template('participant.html')


@app.route('/participant/request', methods=['GET', 'POST'])
@role_required('participant')
def participant_request():
    if request.method == 'POST':
        tag = (request.form.get('tag') or '').strip()
        text = (request.form.get('text') or '').strip()
        if tag not in TAGS:
            flash('Выберите тему из списка.', 'warning')
            return redirect(url_for('participant_request'))
        if len(text) < 10:
            flash('Опишите ситуацию подробнее (минимум 10 символов).', 'warning')
            return redirect(url_for('participant_request'))
        req = Request(user_id=session['user_id'], tag=tag, text=text)
        db.session.add(req)
        db.session.flush()
        log_event('request_created', {'request_id': req.id, 'tag': tag})
        db.session.commit()
        flash('Запрос отправлен. Ведущий увидит его в списке.', 'success')
        return redirect(url_for('participant_requests'))
    return render_template('participant_request.html', tags=TAGS)


@app.route('/participant/requests')
@role_required('participant')
def participant_requests():
    items = Request.query.filter_by(user_id=session['user_id']).order_by(Request.created_at.desc()).all()
    return render_template('participant_requests.html', items=items)


@app.route('/participant/calendar')
@role_required('participant')
def participant_calendar():
    sessions = Session.query.order_by(Session.scheduled_at).all()
    my_regs = {r.session_id: r for r in Registration.query.filter_by(user_id=session['user_id']).all()}
    my_fb = {f.session_id for f in Feedback.query.filter_by(user_id=session['user_id']).all()}
    now = datetime.utcnow()
    return render_template(
        'participant_calendar.html',
        sessions=sessions, my_regs=my_regs, my_fb=my_fb, now=now,
    )


@app.route('/participant/register/<int:session_id>', methods=['POST'])
@role_required('participant')
def participant_register(session_id):
    s = Session.query.get_or_404(session_id)
    existing = Registration.query.filter_by(session_id=s.id, user_id=session['user_id']).first()
    if existing:
        flash('Вы уже записаны на эту сессию.', 'info')
        return redirect(url_for('participant_calendar'))
    if s.max_participants:
        cnt = Registration.query.filter_by(session_id=s.id).count()
        if cnt >= s.max_participants:
            flash('На сессии нет мест.', 'warning')
            return redirect(url_for('participant_calendar'))
    reg = Registration(session_id=s.id, user_id=session['user_id'])
    db.session.add(reg)
    log_event('registered', {'session_id': s.id})
    db.session.commit()
    flash('Вы записаны.', 'success')
    return redirect(url_for('participant_calendar'))


@app.route('/participant/cancel/<int:session_id>', methods=['POST'])
@role_required('participant')
def participant_cancel(session_id):
    reg = Registration.query.filter_by(session_id=session_id, user_id=session['user_id']).first()
    if not reg:
        flash('Записи не найдено.', 'warning')
        return redirect(url_for('participant_calendar'))
    if reg.attended:
        flash('Нельзя отменить — посещение уже отмечено.', 'warning')
        return redirect(url_for('participant_calendar'))
    db.session.delete(reg)
    log_event('cancelled', {'session_id': session_id})
    db.session.commit()
    flash('Запись отменена.', 'info')
    return redirect(url_for('participant_calendar'))


@app.route('/participant/feedback/<int:session_id>', methods=['GET', 'POST'])
@role_required('participant')
def participant_feedback(session_id):
    s = Session.query.get_or_404(session_id)
    reg = Registration.query.filter_by(session_id=s.id, user_id=session['user_id']).first()
    if not reg:
        flash('Обратная связь доступна только участникам сессии.', 'warning')
        return redirect(url_for('participant_calendar'))
    end_time = s.scheduled_at + timedelta(minutes=s.duration_min)
    if datetime.utcnow() < end_time:
        flash('Обратная связь откроется после окончания сессии.', 'info')
        return redirect(url_for('participant_calendar'))
    existing = Feedback.query.filter_by(session_id=s.id, user_id=session['user_id']).first()
    if existing and request.method == 'GET':
        flash('Вы уже отправляли отзыв.', 'info')
        return redirect(url_for('participant_calendar'))
    if request.method == 'POST':
        if existing:
            flash('Отзыв уже отправлен.', 'info')
            return redirect(url_for('participant_calendar'))
        useful = request.form.get('useful') == 'yes'
        took = request.form.get('took')
        if took not in ('yes', 'partly', 'no'):
            flash('Выберите, что взяли из сессии.', 'warning')
            return redirect(url_for('participant_feedback', session_id=s.id))
        fb = Feedback(session_id=s.id, user_id=session['user_id'], useful=useful, took=took)
        db.session.add(fb)
        log_event('feedback_submitted', {'session_id': s.id, 'useful': useful, 'took': took})
        db.session.commit()
        flash('Спасибо за отзыв!', 'success')
        return redirect(url_for('participant_calendar'))
    return render_template('participant_feedback.html', s=s)


# ---------- Кабинет ведущего ----------

@app.route('/leader')
@role_required('leader')
def leader_home():
    new_count = Request.query.filter_by(status='new').count()
    upcoming = Session.query.filter(Session.scheduled_at >= datetime.utcnow()).order_by(Session.scheduled_at).all()
    return render_template('leader.html', new_count=new_count, upcoming=upcoming)


@app.route('/leader/requests')
@role_required('leader')
def leader_requests():
    status = request.args.get('status')
    q = Request.query
    if status in ('new', 'responded', 'resolved'):
        q = q.filter_by(status=status)
    items = q.order_by(Request.created_at.desc()).all()
    return render_template('leader_requests.html', items=items, status=status)


@app.route('/leader/respond/<int:request_id>', methods=['POST'])
@role_required('leader')
def leader_respond(request_id):
    req = Request.query.get_or_404(request_id)
    if req.first_response_at is None:
        req.first_response_at = datetime.utcnow()
        req.status = 'responded'
        log_event('first_response', {'request_id': req.id})
        db.session.commit()
        flash('Первый ответ отмечен.', 'success')
    else:
        flash('Первый ответ уже был отмечен ранее.', 'info')
    return redirect(url_for('leader_requests'))


@app.route('/leader/resolve/<int:request_id>', methods=['POST'])
@role_required('leader')
def leader_resolve(request_id):
    req = Request.query.get_or_404(request_id)
    if req.status != 'resolved':
        req.status = 'resolved'
        req.resolved_at = datetime.utcnow()
        log_event('resolved', {'request_id': req.id})
        db.session.commit()
        flash('Запрос закрыт.', 'success')
    else:
        flash('Запрос уже закрыт.', 'info')
    return redirect(url_for('leader_requests'))


@app.route('/leader/sessions')
@role_required('leader')
def leader_sessions():
    sessions = Session.query.order_by(Session.scheduled_at.desc()).all()
    regs = {}
    for s in sessions:
        regs[s.id] = Registration.query.filter_by(session_id=s.id).all()
    return render_template('leader_sessions.html', sessions=sessions, regs=regs)


@app.route('/leader/attend/<int:registration_id>', methods=['POST'])
@role_required('leader')
def leader_attend(registration_id):
    reg = Registration.query.get_or_404(registration_id)
    if not reg.attended:
        reg.attended = True
        log_event('attended', {'registration_id': reg.id, 'session_id': reg.session_id})
        db.session.commit()
        flash('Посещение отмечено.', 'success')
    else:
        flash('Посещение уже отмечено.', 'info')
    return redirect(url_for('leader_sessions'))


# ---------- Кабинет оператора ----------

@app.route('/operator')
@role_required('operator')
def operator_home():
    return render_template('operator.html')


@app.route('/operator/dashboard')
@role_required('operator')
def operator_dashboard():
    total_requests = Request.query.count()
    by_status = {
        'new': Request.query.filter_by(status='new').count(),
        'responded': Request.query.filter_by(status='responded').count(),
        'resolved': Request.query.filter_by(status='resolved').count(),
    }
    responded = Request.query.filter(Request.first_response_at.isnot(None)).all()
    if responded:
        deltas = [(r.first_response_at - r.created_at).total_seconds() / 3600.0 for r in responded]
        avg_first_response_h = round(sum(deltas) / len(deltas), 2)
    else:
        avg_first_response_h = None

    total_users = User.query.count()
    total_participants = User.query.filter_by(role='participant').count()
    total_sessions = Session.query.count()
    total_regs = Registration.query.count()
    total_attended = Registration.query.filter_by(attended=True).count()
    attendance_rate = round((total_attended / total_regs * 100), 1) if total_regs else None

    total_fb = Feedback.query.count()
    useful_fb = Feedback.query.filter_by(useful=True).count()
    useful_rate = round((useful_fb / total_fb * 100), 1) if total_fb else None

    return render_template(
        'operator_dashboard.html',
        total_requests=total_requests, by_status=by_status,
        avg_first_response_h=avg_first_response_h,
        total_users=total_users, total_participants=total_participants,
        total_sessions=total_sessions, total_regs=total_regs,
        total_attended=total_attended, attendance_rate=attendance_rate,
        total_fb=total_fb, useful_fb=useful_fb, useful_rate=useful_rate,
    )


@app.route('/operator/users', methods=['GET', 'POST'])
@role_required('operator')
def operator_users():
    if request.method == 'POST':
        code = (request.form.get('code') or '').strip().upper()
        role = (request.form.get('role') or '').strip()
        wave = (request.form.get('wave') or '').strip() or None
        if not code:
            flash('Введите код.', 'warning')
            return redirect(url_for('operator_users'))
        if role not in ROLES:
            flash('Некорректная роль.', 'warning')
            return redirect(url_for('operator_users'))
        if User.query.filter_by(code=code).first():
            flash('Такой код уже существует.', 'warning')
            return redirect(url_for('operator_users'))
        u = User(code=code, role=role, wave=wave)
        db.session.add(u)
        db.session.commit()
        flash(f'Пользователь {code} добавлен.', 'success')
        return redirect(url_for('operator_users'))
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('operator_users.html', users=users, roles=ROLES)


@app.route('/operator/sessions', methods=['GET', 'POST'])
@role_required('operator')
def operator_sessions():
    if request.method == 'POST':
        stype = (request.form.get('type') or '').strip()
        title = (request.form.get('title') or '').strip()
        description = (request.form.get('description') or '').strip() or None
        scheduled_str = (request.form.get('scheduled_at') or '').strip()
        duration = request.form.get('duration_min') or '60'
        max_part = (request.form.get('max_participants') or '').strip() or None
        if stype not in SESSION_TYPES:
            flash('Некорректный тип сессии.', 'warning')
            return redirect(url_for('operator_sessions'))
        if not title:
            flash('Введите название.', 'warning')
            return redirect(url_for('operator_sessions'))
        try:
            scheduled = datetime.strptime(scheduled_str, '%Y-%m-%dT%H:%M')
            duration_i = int(duration)
            max_i = int(max_part) if max_part else None
        except (ValueError, TypeError):
            flash('Проверьте дату/длительность/лимит.', 'warning')
            return redirect(url_for('operator_sessions'))
        s = Session(type=stype, title=title, description=description,
                    scheduled_at=scheduled, duration_min=duration_i,
                    max_participants=max_i)
        db.session.add(s)
        db.session.commit()
        flash('Сессия создана.', 'success')
        return redirect(url_for('operator_sessions'))
    sessions = Session.query.order_by(Session.scheduled_at.desc()).all()
    return render_template('operator_sessions.html', sessions=sessions, types=SESSION_TYPES)


@app.route('/operator/export')
@role_required('operator')
def operator_export():
    """Выгрузка CSV: type, id, user_code, ref, value, created_at."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['type', 'id', 'user_code', 'ref', 'value', 'created_at'])

    for r in Request.query.all():
        u = User.query.get(r.user_id)
        writer.writerow(['request', r.id, u.code if u else '', r.tag, r.status,
                         r.created_at.strftime('%Y-%m-%d %H:%M')])
    for s in Session.query.all():
        writer.writerow(['session', s.id, '', s.title, s.type,
                         s.scheduled_at.strftime('%Y-%m-%d %H:%M')])
    for reg in Registration.query.all():
        u = User.query.get(reg.user_id)
        writer.writerow(['registration', reg.id, u.code if u else '',
                         f'session_{reg.session_id}',
                         'attended' if reg.attended else 'registered',
                         reg.registered_at.strftime('%Y-%m-%d %H:%M')])
    for f in Feedback.query.all():
        u = User.query.get(f.user_id)
        writer.writerow(['feedback', f.id, u.code if u else '',
                         f'session_{f.session_id}', f.took,
                         f.submitted_at.strftime('%Y-%m-%d %H:%M')])

    csv_data = output.getvalue()
    output.close()
    return Response(
        csv_data,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=export.csv'},
    )
# ---------- База методик: участник ----------

@app.route('/participant/methods')
@role_required('participant')
def participant_methods():
    tag = request.args.get('tag')
    q = Method.query.filter_by(status='published')
    if tag:
        q = q.filter_by(tag=tag)
    methods = q.order_by(Method.title).all()
    return render_template('participant_methods.html', methods=methods, tags=TAGS, current_tag=tag)


@app.route('/participant/methods/<int:method_id>')
@role_required('participant')
def participant_method_detail(method_id):
    m = Method.query.get_or_404(method_id)
    if m.status != 'published':
        flash('Методика не опубликована.', 'warning')
        return redirect(url_for('participant_methods'))
    return render_template('participant_method.html', m=m)


# ---------- База методик: ведущий ----------

@app.route('/leader/methods')
@role_required('leader')
def leader_methods():
    methods = Method.query.order_by(Method.created_at.desc()).all()
    return render_template('leader_methods.html', methods=methods)


@app.route('/leader/methods/add', methods=['GET', 'POST'])
@role_required('leader')
def leader_method_add():
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        tag = (request.form.get('tag') or '').strip()
        method_type = (request.form.get('method_type') or '').strip()
        description = (request.form.get('description') or '').strip() or None
        target_audience = (request.form.get('target_audience') or '').strip() or None
        source = (request.form.get('source') or '').strip() or None
        link = (request.form.get('link') or '').strip() or None

        if not title:
            flash('Введите название методики.', 'warning')
            return redirect(url_for('leader_method_add'))
        if tag not in TAGS:
            flash('Выберите тему из списка.', 'warning')
            return redirect(url_for('leader_method_add'))
        if method_type and method_type not in METHOD_TYPES:
            flash('Некорректный тип методики.', 'warning')
            return redirect(url_for('leader_method_add'))

        m = Method(
            title=title, tag=tag, method_type=method_type,
            description=description, target_audience=target_audience,
            source=source, link=link, status='published',
            created_by=session['user_id'],
        )
        db.session.add(m)
        db.session.commit()
        flash('Методика добавлена.', 'success')
        return redirect(url_for('leader_methods'))
    return render_template('leader_method_add.html', tags=TAGS, method_types=METHOD_TYPES)


@app.route('/leader/methods/<int:method_id>/delete', methods=['POST'])
@role_required('leader')
def leader_method_delete(method_id):
    m = Method.query.get_or_404(method_id)
    db.session.delete(m)
    db.session.commit()
    flash('Методика удалена.', 'info')
    return redirect(url_for('leader_methods'))

# --- 7. Точка входа ---
if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    debug = os.getenv('FLASK_DEBUG', '1') == '1'
    app.run(host='127.0.0.1', port=port, debug=debug)