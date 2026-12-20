from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)      # admins only
    aadhar_no = db.Column(db.String(12), unique=True, nullable=True)   # voters only
    voter_id = db.Column(db.String(20), unique=True, nullable=True)    # voters only, login id
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='voter')  # voter | admin

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class Election(db.Model):
    __tablename__ = 'elections'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    start_at = db.Column(db.DateTime, nullable=False)
    end_at = db.Column(db.DateTime, nullable=False)

    positions = db.relationship('Position', backref='election',
                                cascade='all, delete-orphan')

    @property
    def status(self):
        now = datetime.now()
        if now < self.start_at:
            return 'upcoming'
        if now > self.end_at:
            return 'closed'
        return 'open'


class Position(db.Model):
    __tablename__ = 'positions'
    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey('elections.id'), nullable=False)
    title = db.Column(db.String(150), nullable=False)

    candidates = db.relationship('Candidate', backref='position',
                                 cascade='all, delete-orphan')


class Candidate(db.Model):
    __tablename__ = 'candidates'
    id = db.Column(db.Integer, primary_key=True)
    position_id = db.Column(db.Integer, db.ForeignKey('positions.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    bio = db.Column(db.Text)


class Eligibility(db.Model):
    __tablename__ = 'eligibility'
    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey('elections.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    voter_token = db.Column(db.String(64), unique=True, nullable=False)
    has_voted = db.Column(db.Boolean, default=False)

    __table_args__ = (db.UniqueConstraint('election_id', 'user_id',
                                          name='uq_eligibility'),)


class Vote(db.Model):
    __tablename__ = 'votes'
    id = db.Column(db.Integer, primary_key=True)
    election_id = db.Column(db.Integer, db.ForeignKey('elections.id'), nullable=False)
    position_id = db.Column(db.Integer, db.ForeignKey('positions.id'), nullable=False)
    candidate_id = db.Column(db.Integer, db.ForeignKey('candidates.id'), nullable=False)
    voter_token = db.Column(db.String(64), nullable=False)

    __table_args__ = (db.UniqueConstraint('position_id', 'voter_token',
                                          name='uq_one_vote_per_position'),)