from flask import Flask, request, jsonify, send_from_directory, session
import os, json, hashlib, uuid
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', os.urandom(32))

# ── Directories ───────────────────────────────────────────
os.makedirs('static/uploads', exist_ok=True)
os.makedirs('static/avatars', exist_ok=True)
os.makedirs('data', exist_ok=True)

U = 'data/users.json'
P = 'data/posts.json'
F = 'data/follows.json'

ALLOWED_MEDIA = {'jpg', 'jpeg', 'png', 'gif', 'webp', 'mp4', 'webm'}
ALLOWED_IMG   = {'jpg', 'jpeg', 'png', 'gif', 'webp'}
app.config['MAX_CONTENT_LENGTH'] = 200 * 1024 * 1024  # 200 MB

# ── Helpers ───────────────────────────────────────────────
def _load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default

def _save(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

for path, default in [(U, {}), (P, []), (F, {})]:
    if not os.path.exists(path):
        _save(path, default)

def hash_pw(pw):
    return hashlib.sha256(f'ytg2024:{pw}'.encode()).hexdigest()

def ext_of(filename):
    return filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'u' not in session:
            return jsonify({'error': 'No autorizado'}), 401
        return f(*args, **kwargs)
    return decorated

# ── Normalize posts on startup ────────────────────────────
def normalize_posts():
    posts = _load(P, [])
    changed = False
    for p in posts:
        if not p.get('id'):
            p['id'] = uuid.uuid4().hex; changed = True
        if not isinstance(p.get('likes'), list):
            p['likes'] = []; changed = True
        if not p.get('type'):
            p['type'] = 'photo'; changed = True
        p.setdefault('comments', [])
        p.setdefault('caption', '')
        p.setdefault('created', '')
    if changed:
        _save(P, posts)

normalize_posts()

# ── Auth ──────────────────────────────────────────────────
@app.route('/')
def home():
    return send_from_directory('.', 'index.html')

@app.route('/register', methods=['POST'])
def register():
    d = request.get_json(silent=True) or {}
    u = (d.get('u') or '').strip()
    p = d.get('p') or ''
    if not u or not p:
        return jsonify({'error': 'Campos requeridos'}), 400
    if len(u) < 3 or len(u) > 20:
        return jsonify({'error': 'Usuario: 3-20 caracteres'}), 400
    if len(p) < 6:
        return jsonify({'error': 'Contraseña: mínimo 6 caracteres'}), 400
    if not u.replace('_','').isalnum():
        return jsonify({'error': 'Solo letras, números y _'}), 400
    users = _load(U, {})
    if u in users:
        return jsonify({'error': 'Usuario ya existe'}), 409
    users[u] = {'password': hash_pw(p), 'bio': '', 'displayName': '', 'avatarUrl': '', 'created': datetime.utcnow().isoformat()}
    _save(U, users)
    session['u'] = u
    return jsonify({'user': u}), 201

@app.route('/login', methods=['POST'])
def login():
    d = request.get_json(silent=True) or {}
    u = (d.get('u') or '').strip()
    p = d.get('p') or ''
    users = _load(U, {})
    user = users.get(u)
    if not user:
        return jsonify({'error': 'Credenciales incorrectas'}), 401
    stored = user['password'] if isinstance(user, dict) else user
    # support old unsalted hashes from original code
    old_hash = hashlib.sha256(p.encode()).hexdigest()
    if stored != hash_pw(p) and stored != old_hash:
        return jsonify({'error': 'Credenciales incorrectas'}), 401
    session['u'] = u
    info = user if isinstance(user, dict) else {}
    return jsonify({'user': u, 'bio': info.get('bio',''), 'displayName': info.get('displayName',''), 'avatarUrl': info.get('avatarUrl','')})

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'ok': True})

@app.route('/me')
@login_required
def me():
    users = _load(U, {})
    info = users.get(session['u'], {})
    if not isinstance(info, dict): info = {}
    return jsonify({'user': session['u'], 'bio': info.get('bio',''), 'displayName': info.get('displayName',''), 'avatarUrl': info.get('avatarUrl','')})

@app.route('/profile', methods=['PATCH'])
@login_required
def update_profile():
    d = request.get_json(silent=True) or {}
    users = _load(U, {})
    u = session['u']
    if isinstance(users.get(u), str):
        users[u] = {'password': users[u], 'bio': '', 'displayName': '', 'avatarUrl': '', 'created': ''}
    users[u]['bio']         = (d.get('bio') or '')[:150]
    users[u]['displayName'] = (d.get('displayName') or '')[:40]
    if d.get('avatarUrl'):
        users[u]['avatarUrl'] = d['avatarUrl'][:500]
    _save(U, users)
    return jsonify({'ok': True})

# ── Upload avatar ─────────────────────────────────────────
@app.route('/upload-avatar', methods=['POST'])
@login_required
def upload_avatar():
    if 'file' not in request.files:
        return jsonify({'error': 'No se encontró archivo'}), 400
    f = request.files['file']
    e = ext_of(f.filename or '')
    if e not in ALLOWED_IMG:
        return jsonify({'error': 'Solo imágenes'}), 400
    f.seek(0, 2); size = f.tell(); f.seek(0)
    if size > 5 * 1024 * 1024:
        return jsonify({'error': 'Máximo 5 MB'}), 400
    filename = f'avatar_{session["u"]}_{uuid.uuid4().hex[:8]}.{e}'
    f.save(os.path.join('static', 'avatars', filename))
    return jsonify({'ok': True, 'url': f'/static/avatars/{filename}'})

# ── Upload media ──────────────────────────────────────────
@app.route('/upload', methods=['POST'])
@login_required
def upload():
    if 'file' not in request.files:
        return jsonify({'error': 'No se encontró archivo'}), 400
    f = request.files['file']
    if not f.filename:
        return jsonify({'error': 'Nombre vacío'}), 400
    e = ext_of(f.filename)
    if e not in ALLOWED_MEDIA:
        return jsonify({'error': f'Formato no permitido: .{e}'}), 400

    safe = f'{uuid.uuid4().hex}.{e}'
    save_path = os.path.join('static', 'uploads', safe)
    f.save(save_path)

    caption = (request.form.get('caption') or '')[:200]
    if e in ('mp4', 'webm'):
        aspect = request.form.get('aspect', 'landscape')
        media_type = 'short' if aspect == 'portrait' else 'video'
    else:
        media_type = 'photo'

    post = {
        'id':       uuid.uuid4().hex,
        'url':      f'/static/uploads/{safe}',
        'type':     media_type,
        'user':     session['u'],
        'caption':  caption,
        'likes':    [],
        'comments': [],
        'created':  datetime.utcnow().isoformat()
    }
    posts = _load(P, [])
    posts.append(post)
    _save(P, posts)
    return jsonify({'ok': True, 'post': post}), 201

# ── Posts feed ────────────────────────────────────────────
@app.route('/posts')
def get_posts():
    all_posts = _load(P, [])

    ft = request.args.get('type', '')
    if ft and ft not in ('', 'foryou'):
        all_posts = [p for p in all_posts if p.get('type') == ft]

    sort = request.args.get('sort', 'recent')
    if sort == 'popular':
        all_posts = sorted(all_posts, key=lambda p: len(p.get('likes') or []), reverse=True)
    else:
        all_posts = sorted(all_posts, key=lambda p: p.get('created', ''), reverse=True)

    cu = session.get('u')
    result = []
    for p in all_posts:
        out = dict(p)
        likes = p.get('likes') or []
        if not isinstance(likes, list): likes = []
        out['liked']      = cu in likes if cu else False
        out['like_count'] = len(likes)
        result.append(out)

    return jsonify(result)

# ── Like ──────────────────────────────────────────────────
@app.route('/like', methods=['POST'])
@login_required
def like():
    d = request.get_json(silent=True) or {}
    post_id = d.get('id')
    if not post_id:
        return jsonify({'error': 'ID requerido'}), 400

    posts = _load(P, [])
    for p in posts:
        if p.get('id') == post_id:
            likes = p.get('likes') or []
            if not isinstance(likes, list): likes = []
            u = session['u']
            if u in likes:
                likes.remove(u); liked = False
            else:
                likes.append(u); liked = True
            p['likes'] = likes
            _save(P, posts)
            return jsonify({'liked': liked, 'count': len(likes)})

    return jsonify({'error': 'Post no encontrado'}), 404

# ── Comment ───────────────────────────────────────────────
@app.route('/comment', methods=['POST'])
@login_required
def comment():
    d = request.get_json(silent=True) or {}
    post_id = d.get('id')
    text = (d.get('text') or '').strip()[:300]
    if not post_id:
        return jsonify({'error': 'ID requerido'}), 400
    if not text:
        return jsonify({'error': 'Comentario vacío'}), 400

    posts = _load(P, [])
    for p in posts:
        if p.get('id') == post_id:
            c = {'id': uuid.uuid4().hex, 'u': session['u'], 't': text, 'created': datetime.utcnow().isoformat()}
            p.setdefault('comments', []).append(c)
            _save(P, posts)
            return jsonify({'ok': True, 'comment': c})

    return jsonify({'error': 'Post no encontrado'}), 404

# ── Delete ────────────────────────────────────────────────
@app.route('/delete/<post_id>', methods=['DELETE'])
@login_required
def delete_post(post_id):
    posts = _load(P, [])
    post = next((p for p in posts if p.get('id') == post_id), None)
    if not post:
        return jsonify({'error': 'Post no encontrado'}), 404
    if post['user'] != session['u']:
        return jsonify({'error': 'No autorizado'}), 403
    fp = post['url'].lstrip('/')
    if os.path.exists(fp):
        os.remove(fp)
    _save(P, [p for p in posts if p.get('id') != post_id])
    return jsonify({'ok': True})

# ── Follow ────────────────────────────────────────────────
@app.route('/follow', methods=['POST'])
@login_required
def follow():
    d = request.get_json(silent=True) or {}
    target = d.get('user')
    me_user = session['u']
    if not target or target == me_user:
        return jsonify({'error': 'Acción inválida'}), 400
    follows = _load(F, {})
    lst = follows.get(me_user, [])
    if target in lst:
        lst.remove(target); following = False
    else:
        lst.append(target); following = True
    follows[me_user] = lst
    _save(F, follows)
    return jsonify({'following': following})

@app.route('/stats/<username>')
def stats(username):
    follows = _load(F, {})
    posts   = _load(P, [])
    followers  = sum(1 for u in follows if username in follows[u])
    following  = len(follows.get(username, []))
    user_posts = len([p for p in posts if p.get('user') == username])
    return jsonify({'followers': followers, 'following': following, 'posts': user_posts})

# ── Static ────────────────────────────────────────────────
@app.route('/static/<path:p>')
def static_files(p):
    return send_from_directory('static', p)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
