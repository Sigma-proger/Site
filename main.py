import os
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for,
                   send_from_directory, session, flash, g, abort)
import db_cmd

app = Flask(__name__)
# У продакшені задай свій ключ: set SECRET_KEY=довгий_випадковий_рядок
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-me')


# ---------- користувач із сесії ----------
@app.before_request
def load_user():
    uid = session.get('user_id')
    g.user = db_cmd.get_user(uid) if uid else None
    if uid and g.user is None:  # користувача більше немає в БД
        session.clear()


@app.context_processor
def inject_user():
    return {'user': g.user}


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            flash('Увійдіть, щоб виконати цю дію.')
            return redirect(url_for('login'))
        return view(*args, **kwargs)
    return wrapper


def can_edit(author_id):
    return g.user is not None and (g.user['is_admin'] or g.user['id'] == author_id)


# ---------- форум ----------
@app.route('/')
def index():
    return render_template('index.html', topics=db_cmd.get_topics(),
                           stats=db_cmd.get_stats(), recent=db_cmd.get_recent_threads())


@app.route('/assets/<path:filename>')
def site_assets(filename):
    return send_from_directory('templates/create-account/assets', filename)


@app.route('/style.css')
def index_css():
    return send_from_directory('templates', 'style.css')


@app.route('/topics/new', methods=['POST'])
@login_required
def new_topic():
    if not g.user['is_admin']:
        abort(403)
    name = request.form.get('name', '').strip()
    if name:
        db_cmd.add_topic(name[:80])
    return redirect(url_for('index'))


@app.route('/topic/<int:topic_id>')
def topic(topic_id):
    t = db_cmd.get_topic(topic_id)
    if t is None:
        abort(404)
    return render_template('sub_topics.html', topic=t, threads=db_cmd.get_subtopics(topic_id))


@app.route('/topic/<int:topic_id>/new', methods=['POST'])
@login_required
def new_thread(topic_id):
    if db_cmd.get_topic(topic_id) is None:
        abort(404)
    title = request.form.get('title', '').strip()
    content = request.form.get('content', '').strip()
    if not title or not content:
        flash('Заповніть і заголовок, і текст повідомлення.')
        return redirect(url_for('topic', topic_id=topic_id))
    sub_id = db_cmd.add_subtopic(topic_id, g.user['id'], title[:120], content[:5000])
    return redirect(url_for('thread', thread_id=sub_id))


@app.route('/thread/<int:thread_id>')
def thread(thread_id):
    t = db_cmd.get_subtopic(thread_id)
    if t is None:
        abort(404)
    return render_template('thread.html', thread=t, posts=db_cmd.get_posts(thread_id),
                           can_edit=can_edit)


@app.route('/thread/<int:thread_id>/reply', methods=['POST'])
@login_required
def reply(thread_id):
    if db_cmd.get_subtopic(thread_id) is None:
        abort(404)
    content = request.form.get('content', '').strip()
    if content:
        db_cmd.add_post(thread_id, g.user['id'], content[:5000])
    else:
        flash('Повідомлення не може бути порожнім.')
    return redirect(url_for('thread', thread_id=thread_id))


@app.route('/thread/<int:thread_id>/delete', methods=['POST'])
@login_required
def delete_thread(thread_id):
    t = db_cmd.get_subtopic(thread_id)
    if t is None:
        abort(404)
    if not can_edit(t['authorID']):
        abort(403)
    db_cmd.delete_subtopic(thread_id)
    return redirect(url_for('topic', topic_id=t['topicID']))


@app.route('/post/<int:post_id>/delete', methods=['POST'])
@login_required
def delete_post(post_id):
    p = db_cmd.get_post(post_id)
    if p is None:
        abort(404)
    if not can_edit(p['authorID']):
        abort(403)
    thread_id = p['subtopicID']
    db_cmd.delete_post(post_id)
    if db_cmd.count_posts(thread_id) == 0:  # видалили останнє повідомлення — тема зникає
        t = db_cmd.get_subtopic(thread_id)
        db_cmd.delete_subtopic(thread_id)
        return redirect(url_for('topic', topic_id=t['topicID']))
    return redirect(url_for('thread', thread_id=thread_id))


# ---------- реєстрація ----------
@app.route('/registration', methods=['GET', 'POST'])
def registration():
    error = None
    if request.method == 'POST':
        name = request.form.get('UserName', '').strip()
        password = request.form.get('Password', '')
        if not 3 <= len(name) <= 20:
            error = 'Username must be 3-20 characters long.'
        elif len(password) < 6:
            error = 'Password must be at least 6 characters long.'
        else:
            uid = db_cmd.add_user(name, password)
            if uid is None:
                error = 'This username is already taken.'
            else:
                session['user_id'] = uid
                return redirect(url_for('index'))
    return render_template('create-account/registration.html', error=error)


@app.route('/registration/style.css')
def registration_css():
    return send_from_directory('templates/create-account', 'style.css')


@app.route('/registration/assets/<path:filename>')
def registration_assets(filename):
    return send_from_directory('templates/create-account/assets', filename)


# ---------- вхід / вихід ----------
@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        user = db_cmd.check_user(request.form.get('UserName', '').strip(),
                                 request.form.get('Password', ''))
        if user:
            session['user_id'] = user['id']
            return redirect(url_for('index'))
        error = 'Wrong username or password.'
    return render_template('create-account/login.html', error=error)


@app.route('/login/style.css')
def login_css():
    return send_from_directory('templates/create-account', 'style.css')


@app.route('/login/assets/<path:filename>')
def login_assets(filename):
    return send_from_directory('templates/create-account/assets', filename)


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


if __name__ == '__main__':
    app.run(debug=True)
