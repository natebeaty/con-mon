from flask import Flask, render_template, request, flash, redirect, url_for, Response, jsonify, session, abort
from flask_sqlalchemy import SQLAlchemy
from flask_mail import Mail, Message
from datetime import datetime, date, time, timedelta
from marshmallow import Schema, fields
from sqlalchemy import and_, or_, func
from flask_admin import Admin, AdminIndexView as _AdminIndexView, expose
from flask_admin.actions import action
from flask_admin.helpers import get_form_data, get_redirect_target
from human_dates import interpret_condate_dates, DATE_FIELDS
from flask_admin.contrib.sqla import ModelView as _ModelView
from flask_admin.form import SecureForm
from flask_admin.theme import Bootstrap4Theme
from dateutil import parser
from icalendar import Calendar, Event
from functools import wraps
import uuid
import re
import config

app = Flask(__name__)
app.config.from_object('config')
db = SQLAlchemy(app)
mail = Mail(app)

### models

tags_conventions = db.Table('tags_conventions',
    db.Column('tag_id', db.Integer, db.ForeignKey('tag.id')),
    db.Column('convention_id', db.Integer, db.ForeignKey('convention.id'))
)

class Tag(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(80))

    def __repr__(self):
        return self.title

class Convention(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250))
    url = db.Column(db.String(250))
    location = db.Column(db.String(250))
    twitter = db.Column(db.String(250))
    condates = db.relationship('Condate',
        backref=db.backref('condates'))
    tags = db.relationship('Tag', secondary=tags_conventions,
        backref=db.backref('conventions', lazy='dynamic'))
    archived = db.Column(db.Boolean)

    def __repr__(self):
        return self.title

class Condate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250))
    notes = db.Column(db.Text)
    public_notes = db.Column(db.Text)
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    registration_opens = db.Column(db.Date)
    registration_closes = db.Column(db.Date)
    published = db.Column(db.Boolean)
    cancelled = db.Column(db.Boolean)
    submission_hash = db.Column(db.String(250))

    convention_id = db.Column(db.Integer, db.ForeignKey('convention.id'))
    convention = db.relationship('Convention',
        backref=db.backref('conventions', lazy='dynamic'))

    def __repr__(self):
        return self.title

class Phrase(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.String(250))
    num_uses = db.Column(db.Integer)

    def __repr__(self):
        return self.body


### json serialization

class TagSchema(Schema):
    class Meta:
        fields = ('id', 'title')

class ConventionSchema(Schema):
    tags = fields.Nested(TagSchema, many=True)
    class Meta:
        fields = ('id', 'title', 'location', 'url', 'tags', 'archived')

class CondateSchema(Schema):
    convention = fields.Nested(ConventionSchema)
    class Meta:
        fields = ('id', 'title', 'notes', 'start_date', 'end_date', 'convention')


### template filters

@app.template_filter()
def timeaway(dt, default='tomorrow'):
    """
    Returns string representing "time away" e.g.
    3 days away, 5 hours away etc.
    """

    now = datetime.utcnow().date()
    diff = dt - now

    if diff.days == 0:
        return ''

    periods = (
        (diff.days / 30, 'month', 'months'),
        # (diff.days / 7, 'week', 'weeks'),
        (diff.days, 'day', 'days'),
    )

    for period, singular, plural in periods:
        if period >= 1:
            return '%s%d %s' % ('~' if singular != 'day' else '', period, singular if period < 2 else plural)

    return default

@app.template_filter()
def in_past(dt):
    """
    Returns true if datetime in past
    """
    now = datetime.utcnow().date()
    return dt < now

@app.template_filter()
def is_past_or_today(dt):
    """
    Returns true if datetime in past
    or today
    """
    now = datetime.utcnow().date()
    return dt <= now

@app.template_filter()
def away_tags(dt):
    """
    Returns a string of tags for
    styling (not currently used)
    """
    output = ''
    if dt > date.today() + timedelta(30):
        output += ' month-away'
    if dt > date.today() + timedelta(60):
        output += ' two-months-away'
    if dt > date.today() + timedelta(90):
        output += ' far-away'
    return output

### helpers

def is_xhr():
    """
    Replacement for request.is_xhr (removed in Werkzeug 1.0)
    """
    return request.headers.get('X-Requested-With', '').lower() == 'xmlhttprequest'

### main views

@app.route('/')
def index():
    """
    Homepage view
    """
    return render_template('index.html',
        conventions = Convention.query.order_by(Convention.title).all(),
        tags = Tag.query.all(),
        settings = app.config,
        condates = Condate.query.filter(Condate.start_date >= date.today(), Condate.published == True).order_by(Condate.start_date).all()
        )

@app.route('/condates.ics')
def condates_ics():
    """
    Pull active condates for calendar
    subscriptions in ics format
    """
    condates = Condate.query.filter(Condate.start_date >= date.today(), Condate.published == True).order_by(Condate.start_date).all()
    cal = Calendar()
    cal.add('prodid','-//Con-Mon//con-mon.com//EN')
    cal.add('version','2.0')
    cal.add('X-WR-CALNAME','Con-Mon')
    for condate in condates:
        e = Event()
        title = condate.title
        # append public_notes to title
        if condate.cancelled and condate.public_notes:
            title += ' (%s)' % re.sub('<[^<]+?>', '', condate.public_notes)
        # set status to cancelled?
        if condate.cancelled:
            e.add('status', 'CANCELLED')
        e.add('summary', title)
        e.add('dtstart', condate.start_date)
        if condate.end_date:
            e.add('dtend', datetime.combine(condate.end_date, time(23, 00)))
        e.add('location',condate.convention.location)
        e.add('url', condate.convention.url)
        cal.add_component(e)

        # any registration dates?
        if condate.registration_opens:
            e = Event()
            e.add('summary', '%s registration opens' % condate.title)
            e.add('dtstart', condate.registration_opens)
            e.add('url', condate.convention.url)
            cal.add_component(e)
        if condate.registration_closes:
            e = Event()
            e.add('summary', '%s registration closes' % condate.title)
            e.add('dtstart', condate.registration_closes)
            e.add('url', condate.convention.url)
            cal.add_component(e)

    return Response(cal.to_ical(), mimetype='text/calendar')

@app.route('/condates.json')
def condates_json():
    """
    Pull condates in json for
    clndr view on homepage
    """
    condates = Condate.query.filter(Condate.start_date >= date.today(), Condate.published == True, Condate.cancelled == False).order_by(Condate.start_date).all()
    result = CondateSchema(many=True).dump(condates)
    return jsonify({'condates': result})

@app.route('/condates', methods=['GET'])
def condates():
    """
    All Condates view
    """
    return render_template('condates.html',
        conventions = Convention.query.order_by(Convention.title).all(),
        tags = Tag.query.all(),
        settings = app.config,
        all_condates = Condate.query.filter(Condate.published == True).order_by(Condate.start_date).all(),
        current_condates = Condate.query.filter(Condate.start_date >= date.today(), Condate.published == True).order_by(Condate.start_date).all()
        )

@app.route('/submit_note', methods=['POST'])
def submit_note():
    """
    Submit note (not currently used)
    """
    msg = Message('New con-mon note from %s' % request.form['note_email'],
        sender = 'hal@con-mon.com',
        reply_to = request.form['note_email'],
        recipients = ['nate@clixel.com'])
    msg.body = '%s\n\nFrom: %s\n' % (request.form['note_body'], request.form['note_email'])
    mail.send(msg)
    flash('Your note was sent ok! Thanks!')
    return redirect(url_for('index'))

@app.route('/approve_condate', methods=['GET'])
def approve_condate():
    """
    Approve condate from email link
    (hash generated on submission)
    """
    condate = Condate.query.filter(Condate.submission_hash == request.args.get('hash')).one()
    if (condate):
        condate.published = True
        db.session.commit()
        flash('Condate approved ok! <a href="%s">Edit Condate</a>' % url_for('condate.edit_view', id=condate.id))
    return redirect(url_for('index'))

@app.route('/submit_condate', methods=['POST'])
def submit_condate():
    """
    User submission of new condate (yay!)
    """
    start_date = request.form.get('start_date', '')
    if request.form.get('diebots_5000', None) or start_date == '' or start_date == str(datetime.now())[:10]:
        if is_xhr():
            return jsonify({ 'message': 'Suspected as spam.' })
        else:
            flash('Suspected as spam.')
            return redirect(url_for('index'))

    convention_id = request.form.get('convention', None)
    if not convention_id:
        return jsonify({ 'message': 'Bad request' })
    elif convention_id == 'other':
        convention = Convention.query.filter(Convention.title == request.form.get('convention_title', '')).first()
        if not convention:
            twitter_handle = request.form.get('convention_twitter', '').replace('@','')
            convention = Convention(
                title = request.form.get('convention_title', ''),
                twitter = twitter_handle,
                location = request.form.get('convention_location', ''),
                url = request.form.get('convention_url', '')
                )
            db.session.add(convention)
            db.session.commit()
        # any tags for convention?
        if request.form.get('convention_tags', None):
            for tag in request.form.getlist('convention_tags'):
                tag = Tag.query.filter(Tag.id == tag).first()
                convention.tags.append(tag)
    else:
        convention = Convention.query.filter(Convention.id == convention_id).first()

    notes = request.form.get('notes', '')
    email = request.form.get('email', None)
    if email:
        notes = '%s (submitted by %s)' % (notes, email)
    title = convention.title + ' ' + start_date[:4]
    condate = Condate(
        convention_id = convention.id,
        title = title,
        start_date = parser.parse(start_date),
        notes = notes,
        published = False,
        cancelled = False,
        submission_hash = uuid.uuid4().hex
        )

    # optional dates
    registration_opens = request.form.get('registration_opens', None)
    registration_closes = request.form.get('registration_closes', None)
    end_date = request.form.get('end_date', None)
    if end_date:
        condate.end_date = parser.parse(end_date)
    if registration_opens:
        condate.registration_opens = parser.parse(registration_opens)
    if registration_closes:
        condate.registration_closes = parser.parse(registration_closes)

    db.session.add(condate)
    db.session.commit()

    # email details
    submit_msg = 'New Condate submission!\n\n'
    submit_msg = submit_msg + 'Convention: %s\n' % convention.title
    submit_msg = submit_msg + 'Start date: %s\n' % condate.start_date
    submit_msg = submit_msg + 'End date: %s\n' % condate.end_date
    submit_msg = submit_msg + 'Registration opens: %s\n' % condate.registration_opens
    submit_msg = submit_msg + 'Registration closes: %s\n' % condate.registration_closes
    if notes:
        submit_msg = submit_msg + '\nNotes:\n%s\n' % notes
    if email:
        submit_msg = submit_msg + '\nSender:\n%s\n' % email
        reply_to = email
    else:
        reply_to = ''
    submit_msg = submit_msg + '\n\nEdit Condate: %s\n' % url_for('condate.edit_view', id=condate.id, _external=True)
    submit_msg = submit_msg + 'Approve: %sapprove_condate?hash=%s\n' % (request.url_root, condate.submission_hash)
    if convention_id == 'other':
        submit_msg = submit_msg + 'Edit Convention: %s\n' % url_for('convention.edit_view', id=convention.id, _external=True)
    msg = Message('New con-mon submission (%s)' % condate.title,
        sender = 'hal@con-mon.com',
        reply_to = reply_to,
        recipients = ['nate@clixel.com'])
    msg.body = submit_msg
    mail.send(msg)

    if is_xhr():
        return jsonify({
            'success': True,
            'message': 'The condate was submitted ok and is in review!'
            })
    else:
        flash('The condate was submitted ok and is in review!')
        return redirect(url_for('index'))

### admin views


# basic auth
def check_auth(username, password):
    return username == config.ADMIN_USERNAME and password == config.ADMIN_PASSWORD

def authenticate():
    return Response(
    'Oops you did not log in ok.', 401,
    { 'WWW-Authenticate': 'Basic realm="Login Required"' })

def is_authenticated():
    auth = request.authorization
    return auth and check_auth(auth.username, auth.password)


class AdminAuthMixin:
    """
    Basic auth for all admin views
    """
    def is_accessible(self):
        return is_authenticated()

    def inaccessible_callback(self, name, **kwargs):
        return authenticate()

class QuickAddForm(SecureForm):
    """
    CSRF only; the quick add view reads its free-text date fields itself
    """
    pass

def quick_add_title(convention, start_date):
    return '%s %s' % (convention.title, start_date.year)

def format_date(d):
    return d.strftime('%a, %b %-d, %Y') if d else ''

def format_date_range(start, end=None):
    if not end or end == start:
        return format_date(start)
    if start.year == end.year:
        return '%s – %s' % (start.strftime('%a, %b %-d'), format_date(end))
    return '%s – %s' % (format_date(start), format_date(end))

class AdminIndexView(AdminAuthMixin, _AdminIndexView):
    @expose('/')
    def index(self):
        """
        Dashboard: things that need attention, and what's coming up
        """
        today = date.today()
        published = and_(Condate.published == True, Condate.cancelled.isnot(True))

        # submissions waiting to be approved
        pending = Condate.query.filter(Condate.published.isnot(True), Condate.cancelled.isnot(True), Condate.start_date >= today).order_by(Condate.start_date).all()
        stale_pending = Condate.query.filter(Condate.published.isnot(True), Condate.start_date < today).count()

        # active conventions with no upcoming published condate
        last_dates = db.session.query(Condate.convention_id, func.max(Condate.start_date).label('last_date')).filter(Condate.published == True).group_by(Condate.convention_id).subquery()
        needs_dates = db.session.query(Convention, last_dates.c.last_date) \
            .outerjoin(last_dates, last_dates.c.convention_id == Convention.id) \
            .filter(Convention.archived.isnot(True), or_(last_dates.c.last_date == None, last_dates.c.last_date < today)) \
            .order_by(last_dates.c.last_date.desc()).all()

        # bluesky posts cronjobs.py will make in the next two weeks (same rules as the cronjob)
        social_posts = []
        indie_tag = Tag.query.filter(Tag.title == 'Indie').first()
        if indie_tag:
            social_filter = and_(Condate.published == True, Condate.cancelled == False, Condate.convention.has(Convention.tags.contains(indie_tag)))
            for column, days_before, label in (
                (Condate.start_date, 7, 'is a week away'),
                (Condate.start_date, 30, 'is a month away'),
                (Condate.registration_closes, 7, 'registration closes in a week'),
            ):
                window_start = today + timedelta(days=days_before)
                for c in Condate.query.filter(social_filter, column >= window_start, column < window_start + timedelta(days=14)).all():
                    social_posts.append((getattr(c, column.key) - timedelta(days=days_before), c, label))
            social_posts.sort(key=lambda p: (p[0], p[1].title))

        # published condates in the next 30 days
        coming_up = Condate.query.filter(Condate.published == True, Condate.start_date >= today, Condate.start_date <= today + timedelta(days=30)).order_by(Condate.start_date).all()

        # newest published condates (no publish timestamp, so newest by id)
        recently_added = Condate.query.filter(published).order_by(Condate.id.desc()).limit(10).all()

        return self.render('admin/index.html',
            today = today,
            pending = pending,
            stale_pending = stale_pending,
            needs_dates = needs_dates,
            social_posts = social_posts,
            coming_up = coming_up,
            recently_added = recently_added,
            action_form = condate_admin.action_form(),
            )

class ModelView(AdminAuthMixin, _ModelView):
    form_base_class = SecureForm

    @expose('/<int:id>/')
    def legacy_edit_view(self, id):
        """
        Redirect old Flask-SuperAdmin edit urls (e.g. /admin/condate/5/)
        still floating around in emails
        """
        return redirect(self.get_url('.edit_view', id=id))

class ConventionAdmin(ModelView):
    column_list = form_columns = ('title', 'location', 'url', 'twitter', 'tags', 'archived',)
    column_searchable_list = ('title', 'location',)
    column_filters = ('archived',)

class TagAdmin(ModelView):
    column_list = form_columns = ('title',)

class CondateAdmin(ModelView):
    form_columns = ('convention', 'title', 'start_date', 'end_date', 'registration_opens', 'registration_closes', 'published', 'cancelled', 'notes', 'public_notes', 'submission_hash',)
    column_list = ('title', 'start_date', 'end_date', 'registration_opens', 'registration_closes', 'published', 'cancelled', )
    column_searchable_list = ('title',)
    column_filters = ('published', 'cancelled', 'start_date',)

    @action('publish', 'Publish', 'Publish the selected condates?')
    def action_publish(self, ids):
        condates = Condate.query.filter(Condate.id.in_(ids)).all()
        for condate in condates:
            condate.published = True
        db.session.commit()
        flash('Published %s' % ', '.join(c.title for c in condates))

    @action('unpublish', 'Unpublish', 'Unpublish the selected condates?')
    def action_unpublish(self, ids):
        condates = Condate.query.filter(Condate.id.in_(ids)).all()
        for condate in condates:
            condate.published = False
        db.session.commit()
        flash('Unpublished %s' % ', '.join(c.title for c in condates))

    def create_form(self, obj=None):
        """
        Prefill convention + title from ?convention_id= (used by dashboard "add" links)
        """
        form = super().create_form(obj)
        convention_id = request.args.get('convention_id', type=int)
        if request.method == 'GET' and convention_id:
            convention = db.session.get(Convention, convention_id)
            if convention:
                form.convention.data = convention
                last = Condate.query.filter(Condate.convention_id == convention.id).order_by(Condate.start_date.desc()).first()
                year = last.start_date.year + 1 if last and last.start_date else date.today().year
                form.title.data = '%s %s' % (convention.title, year)
        return form

    @expose('/quick/<int:convention_id>/', methods=('GET', 'POST'))
    def quick_add_view(self, convention_id):
        """
        Simple add form for a convention's next condate:
        free-text dates, published on save
        """
        convention = db.get_or_404(Convention, convention_id)
        return_url = get_redirect_target() or self.get_url('admin.index')
        form = QuickAddForm(get_form_data())
        values = request.form if request.method == 'POST' else {}
        errors = {}

        if request.method == 'POST':
            dates, errors = interpret_condate_dates(request.form)
            if not form.validate():
                errors['_form'] = 'The form expired, please submit it again.'
            if not errors:
                duplicate = Condate.query.filter(Condate.convention_id == convention.id, Condate.start_date == dates['start_date']).first()
                if duplicate:
                    errors['start_date'] = '%s already starts on that date' % duplicate.title
            if not errors:
                condate = Condate(
                    convention_id = convention.id,
                    title = quick_add_title(convention, dates['start_date']),
                    published = True,
                    cancelled = False,
                    **dates
                    )
                db.session.add(condate)
                db.session.commit()
                flash('Published %s (%s)' % (condate.title, format_date_range(condate.start_date, condate.end_date)), 'success')
                return redirect(return_url)

        last = Condate.query.filter(Condate.convention_id == convention.id, Condate.published == True).order_by(Condate.start_date.desc()).first()
        return self.render('admin/quick_add.html',
            convention = convention,
            last = last,
            form = form,
            values = values,
            errors = errors,
            return_url = return_url,
            format_date = format_date,
            format_date_range = format_date_range,
            )

    @expose('/quick/<int:convention_id>/preview')
    def quick_add_preview(self, convention_id):
        """
        Live preview of how the quick add form's dates will be read
        """
        convention = db.get_or_404(Convention, convention_id)
        dates, errors = interpret_condate_dates(request.args)
        start = dates.get('start_date')
        return jsonify({
            'title': quick_add_title(convention, start) if start else None,
            'fields': {f: {
                'date': format_date(dates[f]) if f in dates else None,
                'error': errors.get(f) if request.args.get(f, '').strip() else None,
                } for f in DATE_FIELDS},
            })

class PhraseAdmin(ModelView):
    column_list = form_columns = ('body','num_uses',)

condate_admin = CondateAdmin(Condate, db)

admin = Admin(app, index_view=AdminIndexView(), name='Con Mon', theme=Bootstrap4Theme())
admin.add_view(ConventionAdmin(Convention, db))
admin.add_view(condate_admin)
admin.add_view(TagAdmin(Tag, db))
admin.add_view(PhraseAdmin(Phrase, db))

### fire up the mothership

if __name__ == '__main__':
    app.run(host='0.0.0.0')
    # app.run(host='0.0.0.0', port=8080)
