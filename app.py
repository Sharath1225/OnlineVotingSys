import uuid
from datetime import datetime
from functools import wraps

from flask import (Flask, render_template, redirect, url_for,
                   request, flash, abort, session)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)

from models import db, User, Election, Position, Candidate, Eligibility, Vote

app = Flask(__name__)
app.config['SECRET_KEY'] = 'change-me-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///voting.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

with app.app_context():
    db.create_all()

login_manager = LoginManager(app)
login_manager.login_view = 'login'          # default (voter) login
login_manager.login_message = 'Please log in to continue.'


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            # unauthenticated -> admin login page, preserving next
            return redirect(url_for('admin_login', next=request.path))
        if current_user.role != 'admin':
            abort(403)
        return f(*args, **kwargs)
    return wrapper


def voter_required(f):
    """Use on voter-only pages so an admin can't use the voter flow."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('login', next=request.path))
        if current_user.role != 'voter':
            abort(403)
        return f(*args, **kwargs)
    return wrapper


# ---------- Landing ----------
@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('admin') if current_user.role == 'admin'
                        else url_for('dashboard'))
    return render_template('index.html',
                           login_url=url_for('login'),
                           admin_url=url_for('admin_login'))


# ---------- Voter auth ----------

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    # Load any previously-validated (but not yet logged-in) user
    pending_user = None
    pending_uid = session.get('pending_user_id')
    if pending_uid:
        pending_user = db.session.get(User, pending_uid)
        if not pending_user or pending_user.role != 'voter':
            session.pop('pending_user_id', None)
            pending_user = None

    if request.method == 'POST':
        action = request.form.get('action', 'validate')

        if action == 'validate':
            aadhar_no = request.form['aadhar_no'].strip()
            pw = request.form['password']

            if len(aadhar_no) != 12 or not aadhar_no.isdigit():
                flash('Aadhar No. must be exactly 12 digits.', 'error')
                session.pop('pending_user_id', None)
                pending_user = None
            else:
                u = User.query.filter_by(aadhar_no=aadhar_no).first()

                if not u:
                    flash('This Aadhar No. is not registered. Contact the admin.', 'error')
                    session.pop('pending_user_id', None)
                    pending_user = None
                elif u.role != 'voter':
                    flash('This is the voter login. Admins must use the admin login page.', 'error')
                    session.pop('pending_user_id', None)
                    pending_user = None
                elif not u.check_password(pw):
                    flash('Incorrect password. Please try again.', 'error')
                    session.pop('pending_user_id', None)
                    pending_user = None
                else:
                    session['pending_user_id'] = u.id
                    pending_user = u
                    flash('Credentials verified. Click Login to enter your dashboard.', 'success')

        elif action == 'login':
            uid = session.get('pending_user_id')
            u = db.session.get(User, uid) if uid else None
            if not u or u.role != 'voter':
                session.pop('pending_user_id', None)
                flash('Session expired. Please validate your credentials again.', 'error')
                pending_user = None
            else:
                session.pop('pending_user_id', None)
                login_user(u)
                return redirect(url_for('dashboard'))

    return render_template('login.html',
                           pending_user=pending_user,
                           next=request.args.get('next', ''),
                           admin_url=url_for('admin_login'))

def welcome():
    return render_template('welcome.html')

# ---------- Admin auth ----------

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        pw = request.form['password']
        u = User.query.filter_by(email=email).first()

        if not u or not u.check_password(pw):
            flash('Invalid email or password.', 'error')
        elif u.role != 'admin':
            flash('This is the admin login. Voters must use the voter login page.',
                  'error')
        else:
            login_user(u)
            nxt = request.args.get('next') or request.form.get('next')
            return redirect(nxt or url_for('admin'))

    return render_template('admin_login.html',
                           next=request.args.get('next', ''),
                           voter_url=url_for('login'))


@app.route('/logout')
@login_required
def logout():
    was_admin = current_user.role == 'admin'
    logout_user()
    return redirect(url_for('admin_login') if was_admin else url_for('login'))


# ---------- Voter pages ----------

@app.route('/dashboard')
@voter_required
def dashboard():
    elections = Election.query.order_by(Election.start_at.desc()).all()
    return render_template('dashboard.html', elections=elections)


@app.route('/election/<int:eid>/vote', methods=['GET', 'POST'])
@voter_required
def vote(eid):
    election = Election.query.get_or_404(eid)
    if election.status != 'open':
        flash('This election is not open for voting.', 'error')
        return redirect(url_for('dashboard'))

    elig = Eligibility.query.filter_by(election_id=eid, user_id=current_user.id).first()
    if not elig:
        elig = Eligibility(election_id=eid, user_id=current_user.id,
                           voter_token=uuid.uuid4().hex)
        db.session.add(elig)
        db.session.commit()

    if elig.has_voted:
        flash('You have already voted in this election.', 'info')
        return redirect(url_for('results', eid=eid))

    if request.method == 'POST':
        try:
            for pos in election.positions:
                cid = request.form.get(f'position_{pos.id}')
                if cid:
                    db.session.add(Vote(
                        election_id=eid, position_id=pos.id,
                        candidate_id=int(cid), voter_token=elig.voter_token))
            elig.has_voted = True
            db.session.commit()
            flash('Your vote has been recorded. Thank you!', 'success')
            return redirect(url_for('results', eid=eid))
        except Exception as e:
            db.session.rollback()
            flash('Error recording vote: ' + str(e), 'error')

    return render_template('vote.html', election=election)


@app.route('/election/<int:eid>/results')
@login_required
def results(eid):
    election = Election.query.get_or_404(eid)
    if election.status == 'open' and current_user.role != 'admin':
        flash('Results are visible after the election closes.', 'info')
        return redirect(url_for('dashboard'))

    tallies = []
    for pos in election.positions:
        rows = [(c, Vote.query.filter_by(position_id=pos.id, candidate_id=c.id).count())
                for c in pos.candidates]
        tallies.append((pos, rows))
    return render_template('results.html', election=election, tallies=tallies)


# ---------- Admin pages (unchanged bodies) ----------

@app.route('/admin')
@admin_required
def admin():
    elections = Election.query.order_by(Election.start_at.desc()).all()
    voters = User.query.filter_by(role='voter').order_by(User.name).all()

    stats = {
        'voters': len(voters),
        'elections': len(elections),
        'open': sum(1 for e in elections if e.status == 'open'),
        'closed': sum(1 for e in elections if e.status == 'closed'),
    }
    return render_template('admin.html',
                           elections=elections, voters=voters, stats=stats)


@app.route('/admin/voter/create', methods=['POST'])
@admin_required
def create_voter():
    name = request.form['name'].strip()
    aadhar_no = request.form['aadhar_no'].strip()
    voter_id = request.form['voter_id'].strip().upper()
    pw = request.form['password']

    if not name or not aadhar_no or not voter_id or not pw:
        flash('All fields are required.', 'error')
        return redirect(url_for('admin'))

    if len(aadhar_no) != 12 or not aadhar_no.isdigit():
        flash('Aadhar number must be 12 digits.', 'error')
        return redirect(url_for('admin'))

    if User.query.filter_by(voter_id=voter_id).first():
        flash('That Voter ID is already registered.', 'error')
        return redirect(url_for('admin'))

    if User.query.filter_by(aadhar_no=aadhar_no).first():
        flash('That Aadhar number is already registered.', 'error')
        return redirect(url_for('admin'))

    u = User(name=name, aadhar_no=aadhar_no, voter_id=voter_id, role='voter')
    u.set_password(pw)
    db.session.add(u)
    db.session.commit()
    flash(f'Voter {voter_id} created.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/voter/<int:uid>/delete', methods=['POST'])
@admin_required
def delete_voter(uid):
    u = User.query.get_or_404(uid)
    if u.role == 'admin':
        abort(400)
    db.session.delete(u)
    db.session.commit()
    flash(f'Voter {u.email} removed.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/election/create', methods=['POST'])
@admin_required
def create_election():
    title = request.form['title'].strip()
    desc = request.form.get('description', '').strip()
    try:
        start = datetime.fromisoformat(request.form['start_at'])
        end = datetime.fromisoformat(request.form['end_at'])
    except ValueError:
        flash('Invalid date format.', 'error')
        return redirect(url_for('admin'))
    if end <= start:
        flash('End time must be after start time.', 'error')
        return redirect(url_for('admin'))
    db.session.add(Election(title=title, description=desc,
                            start_at=start, end_at=end))
    db.session.commit()
    flash('Election created.', 'success')
    return redirect(url_for('admin'))


@app.route('/admin/election/<int:eid>')
@admin_required
def admin_election(eid):
    election = Election.query.get_or_404(eid)
    return render_template('admin_election.html', election=election)


@app.route('/admin/election/<int:eid>/position', methods=['POST'])
@admin_required
def add_position(eid):
    Election.query.get_or_404(eid)
    db.session.add(Position(election_id=eid, title=request.form['title'].strip()))
    db.session.commit()
    return redirect(url_for('admin_election', eid=eid))


@app.route('/admin/position/<int:pid>/candidate', methods=['POST'])
@admin_required
def add_candidate(pid):
    p = Position.query.get_or_404(pid)
    db.session.add(Candidate(position_id=pid,
                             name=request.form['name'].strip(),
                             bio=request.form.get('bio', '')))
    db.session.commit()
    return redirect(url_for('admin_election', eid=p.election_id))


if __name__ == '__main__':
    app.run(debug=True)