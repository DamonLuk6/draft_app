#luk

from flask import Flask, render_template, url_for, request, flash, redirect, Response
from flask_sqlalchemy import SQLAlchemy
import pandas as pd
from forms import TierForm
from draft_sheet import generateDraftSheet

app = Flask(__name__)

app.config['SECRET_KEY'] = 'e6958684b626fad00305cd8a24d73b9d'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db' #connection string, site.db is the file name, basically sets up a connection to use sqllite

db = SQLAlchemy(app) #creates a db object

class Tiers(db.Model): #table blueprint
    id = db.Column(db.Integer, primary_key = True) #unique id for each row
    gender = db.Column(db.String, unique = True, nullable = False) 
    tier_1 = db.Column(db.Integer, nullable = False, default = 0)
    tier_2 = db.Column(db.Integer, nullable = False, default = 0)

    def __repr__(self):
        return f"gender: {self.gender}, tier 1: {self.tier_1}, tier 2: {self.tier_2}"

class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False)
    players = db.relationship('TeamPlayer', backref='team')


class TeamPlayer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    usau_id = db.Column(db.String, unique=True, nullable=False)
    is_captain = db.Column(db.Boolean, nullable=False, default=False)


def seed_tiers(): #used to create the first rows for each gender everytime table is created. 
    for gender in ("Man/Boy", "Woman/Girl"):
        if not Tiers.query.filter_by(gender = gender).first(): ## look up what these query mean ## DIG DEEPER INTO SQL ALCHEMY
            db.session.add(Tiers(gender = gender, tier_1 = 0, tier_2 = 0))
    db.session.commit()

def get_tier_cutoffs():
    return {
        row.gender: {"tier_1": row.tier_1, "tier_2": row.tier_2}
        for row in Tiers.query.all()
    }


def save_tier_cutoffs(cutoffs):
    for gender, values in cutoffs.items():
        row = Tiers.query.filter_by(gender=gender).first()
        row.tier_1 = values["tier_1"]
        row.tier_2 = values["tier_2"]
    db.session.commit()

@app.route("/")
@app.route("/home")
def home():
    return render_template("index.html")

@app.route("/scoring", methods = ['GET', 'POST'])
def scoring():
    df = pd.read_csv("data/scoring.csv")
    df['manual adjustment'] = df['manual adjustment'].astype(float)
    players = df.to_dict("records")
    columns = df.columns.tolist()

    if request.method == "POST":
        for key, value in request.form.items():
            if not value.strip():
                continue
            df.loc[df['USAU_member_id'].astype(str) == key, 'manual adjustment'] = float(value)
        df.to_csv("data/scoring.csv", index=False)
        flash('Manual adjustments saved!', 'success')
        
        return redirect(url_for('tier'))
    
    return render_template("scoring-sheet.html", title = 'Scoring Sheet', players = players, columns = columns)


@app.route("/tier", methods = ['GET', 'POST'])
def tier():
    df = pd.DataFrame()
    form = TierForm()
    if form.validate_on_submit():

        submitted_cutoff_input = {
            "Man/Boy": {"tier_1": form.mmpOneCutOff.data, "tier_2":form.mmpTwoCutOff.data},
            "Woman/Girl": {"tier_1":form.wmpOneCutOff.data, "tier_2":form.wmpTwoCutOff.data}
        }

        save_tier_cutoffs(submitted_cutoff_input)
        flash('Tier cutoffs saved!', 'success')
        return redirect(url_for('tier'))




    tier_cutoff = get_tier_cutoffs()
    if request.method == 'GET':
        form.mmpOneCutOff.data = tier_cutoff["Man/Boy"]["tier_1"]
        form.mmpTwoCutOff.data = tier_cutoff["Man/Boy"]["tier_2"]
        form.wmpOneCutOff.data = tier_cutoff["Woman/Girl"]["tier_1"]
        form.wmpTwoCutOff.data = tier_cutoff["Woman/Girl"]["tier_2"]



    df = generateDraftSheet(tier_cutoff)
    df['rank by gender'] = df['rank by gender'].astype(int)
    df = df[['Name', 'rank by gender', 'gender_id', 'tier', 'final rating']].sort_values(by = ['tier', 'gender_id', 'final rating'], ascending = [True, True, False])

    players = df.to_dict('records')
    columns = df.columns.tolist()

    return render_template('tier.html', title = 'Tiers', form = form, players = players, columns = columns)

@app.route("/draftsheet")
def draftsheet():
    tier_cutoff = get_tier_cutoffs()
    df = generateDraftSheet(tier_cutoff)
    players = df.to_dict('records')
    columns = df.columns.tolist()

    return render_template("draft-sheet.html", title = 'Draft Sheet', players = players, columns = columns)


@app.route("/draftsheet/export")
def export_draftsheet():
    tier_cutoff = get_tier_cutoffs()
    df = generateDraftSheet(tier_cutoff)
    csv_data = df.to_csv(index=False, float_format="%.3f")

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=draft_sheet.csv"}
    )

ROSTER_SIZE = 14  # rows to show per team; change to your roster size

@app.route("/draftboard")
def draftboard():
    tier_cutoff = get_tier_cutoffs()
    df = generateDraftSheet(tier_cutoff)
    ids = df['USAU_member_id'].astype(str)
    ratings = dict(zip(ids, df['final rating']))
    names = dict(zip(ids, df['Name']))

    rows = []
    board = []
    for team in Team.query.order_by(Team.id).all():
        captains = [p for p in team.players if p.is_captain]
        rows.append({
            "team": team.name,
            "captains": ", ".join(names.get(c.usau_id, c.usau_id) for c in captains),
            "score": round(sum(ratings.get(c.usau_id, 0) for c in captains), 2),
        })
        board.append({
            "team": team.name,
            "players": [
                {"name": names.get(p.usau_id, p.usau_id), "is_captain": p.is_captain}
                for p in sorted(team.players, key=lambda p: p.id)
            ],
        })

    rows.sort(key=lambda r: r["score"], reverse=False)
    num_rows = max([ROSTER_SIZE] + [len(t["players"]) for t in board])
    return render_template("draft-board.html", title="Draft Board",
                           rows=rows, board=board, num_rows=num_rows)


@app.route("/draftboard/new", methods=["GET", "POST"])
def new_draft():
    tier_cutoff = get_tier_cutoffs()
    df = generateDraftSheet(tier_cutoff)
    players = [
        {"id": str(pid), "name": name}
        for pid, name in zip(df['USAU_member_id'], df['Name'])
    ]
    players.sort(key=lambda p: p["name"])

    if request.method == "POST":
        n = int(request.form["num_teams"])

        chosen = []
        for i in range(1, n + 1):
            for field in (f"captain1_{i}", f"captain2_{i}"):
                pid = request.form.get(field)
                if pid:
                    chosen.append(pid)

        if len(chosen) != len(set(chosen)):
            flash("A player was selected as captain more than once.", "danger")
            return redirect(url_for("new_draft", n=n))

        TeamPlayer.query.delete()
        Team.query.delete()

        for i in range(1, n + 1):
            team = Team(name=f"Team {i}")
            for field in (f"captain1_{i}", f"captain2_{i}"):
                pid = request.form.get(field)
                if pid:
                    team.players.append(TeamPlayer(usau_id=pid, is_captain=True))
            db.session.add(team)

        db.session.commit()
        flash("New draft created.", "success")
        return redirect(url_for("draftboard"))

    n = request.args.get("n", type=int)
    return render_template("new-draft.html", title="New Draft", n=n, players=players)

if __name__ == "__main__":
    with app.app_context(): #creates the sqllite table 
        db.create_all() #creates any table that doesn't exist yet, where sites.db and tiers are created 
        seed_tiers()
        
    app.run(debug=True)