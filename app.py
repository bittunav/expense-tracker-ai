from groq import Groq
import os
from flask import Flask, render_template, request, redirect, url_for, flash, Response
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, login_required, logout_user, current_user, UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime
from sqlalchemy import func

app = Flask(__name__)

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expenses.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'my-secret-key'

client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

db = SQLAlchemy(app)

# ---------------- LOGIN MANAGER ----------------

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# ---------------- DATABASE MODELS ----------------

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    description = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)

# ---------------- CREATE DATABASE ----------------

with app.app_context():
    db.create_all()

# ---------------- USER LOADER ----------------

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ---------------- CONSTANTS ----------------

CATEGORIES = ['Food', 'Transport', 'Rent', 'Utilities', 'Health']

# ---------------- REGISTER ----------------

@app.route("/register", methods=["GET","POST"])
def register():

    if request.method == "POST":

        username = request.form.get("username")
        password = request.form.get("password")

        if User.query.filter_by(username=username).first():
            flash("User already exists","error")
            return redirect(url_for("register"))

        hashed = generate_password_hash(password)

        user = User(username=username, password=hashed)

        db.session.add(user)
        db.session.commit()

        flash("Account created successfully","success")

        return redirect(url_for("login"))

    return render_template("register.html")

# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET","POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username")
        password = request.form.get("password")

        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password,password):

            login_user(user)

            return redirect(url_for("index"))

        flash("Invalid username or password","error")

    return render_template("login.html")

# ---------------- LOGOUT ----------------

@app.route("/logout")
@login_required
def logout():

    logout_user()

    return redirect(url_for("login"))

# ---------------- DASHBOARD ----------------

@app.route("/")
@login_required
def index():

    start = request.args.get("start")
    end = request.args.get("end")
    category = request.args.get("category")

    query = Expense.query.filter_by(user_id=current_user.id)

    # FILTER BY DATE
    if start:
        start_date = datetime.strptime(start,"%Y-%m-%d").date()
        query = query.filter(Expense.date >= start_date)

    if end:
        end_date = datetime.strptime(end,"%Y-%m-%d").date()
        query = query.filter(Expense.date <= end_date)

    # FILTER BY CATEGORY
    if category:
        query = query.filter(Expense.category == category)

    expenses = query.order_by(Expense.date.desc()).all()

    total = round(sum(e.amount for e in expenses),2)

    # CATEGORY CHART
    cat_rows = db.session.query(
        Expense.category,
        func.sum(Expense.amount)
    ).filter_by(user_id=current_user.id)\
     .group_by(Expense.category).all()

    cat_labels = [c for c,_ in cat_rows]
    cat_values = [float(v) for _,v in cat_rows]

    # DAY CHART
    day_rows = db.session.query(
        Expense.date,
        func.sum(Expense.amount)
    ).filter_by(user_id=current_user.id)\
     .group_by(Expense.date)\
     .order_by(Expense.date).all()

    day_labels = [d.isoformat() for d,_ in day_rows]
    day_values = [float(v) for _,v in day_rows]

    return render_template(
        "index.html",
        expenses=expenses,
        categories=CATEGORIES,
        total=total,
        today=date.today().isoformat(),
        cat_labels=cat_labels,
        cat_values=cat_values,
        day_labels=day_labels,
        day_values=day_values
    )
# ---------------- ADD EXPENSE ----------------

@app.route("/add", methods=["POST"])
@login_required
def add():

    description = request.form.get("description")
    amount = float(request.form.get("amount"))
    category = request.form.get("category")
    date_str = request.form.get("date")

    d = datetime.strptime(date_str,"%Y-%m-%d").date()

    e = Expense(
        description=description,
        amount=amount,
        category=category,
        date=d,
        user_id=current_user.id
    )

    db.session.add(e)
    db.session.commit()

    flash("Expense added","success")

    return redirect(url_for("index"))

# ---------------- DELETE ----------------

@app.route("/delete/<int:expense_id>", methods=["POST"])
@login_required
def delete(expense_id):

    e = Expense.query.get_or_404(expense_id)

    if e.user_id != current_user.id:
        flash("Unauthorized","error")
        return redirect(url_for("index"))

    db.session.delete(e)
    db.session.commit()

    flash("Expense deleted","success")

    return redirect(url_for("index"))

# ---------------- EXPORT CSV ----------------

@app.route("/export.csv")
@login_required
def export_csv():

    expenses = Expense.query.filter_by(user_id=current_user.id)\
        .order_by(Expense.date).all()

    lines = ["date,description,category,amount"]

    for e in expenses:
        lines.append(f"{e.date},{e.description},{e.category},{e.amount}")

    csv_data = "\n".join(lines)

    return Response(
        csv_data,
        headers={
            "Content-Type":"text/csv",
            "Content-Disposition":"attachment; filename=expenses.csv"
        }
    )
# ---------------- EDIT PAGE ----------------

@app.route("/edit/<int:expense_id>")
@login_required
def edit(expense_id):

    expense = Expense.query.get_or_404(expense_id)

    if expense.user_id != current_user.id:
        flash("Unauthorized","error")
        return redirect(url_for("index"))

    return render_template(
        "edit.html",
        expense=expense,
        categories=CATEGORIES
    )


# ---------------- UPDATE EXPENSE ----------------

@app.route("/edit/<int:expense_id>", methods=["POST"])
@login_required
def edit_post(expense_id):

    expense = Expense.query.get_or_404(expense_id)

    description = request.form.get("description")
    amount = float(request.form.get("amount"))
    category = request.form.get("category")
    date_str = request.form.get("date")

    d = datetime.strptime(date_str,"%Y-%m-%d").date()

    expense.description = description
    expense.amount = amount
    expense.category = category
    expense.date = d

    db.session.commit()

    flash("Expense updated","success")

    return redirect(url_for("index"))

#--------------CHATBOT----------------------

@app.route("/chat", methods=["POST"])
@login_required
def chat():

    message = request.json.get("message").lower()

    if "total" in message:

        total = db.session.query(func.sum(Expense.amount))\
            .filter_by(user_id=current_user.id).scalar()

        return {"reply": f"Your total expense is ₹{total or 0}"}


    elif "today" in message:

        total = db.session.query(func.sum(Expense.amount))\
            .filter_by(user_id=current_user.id)\
            .filter(Expense.date == date.today()).scalar()

        return {"reply": f"You spent ₹{total or 0} today"}


    elif "food" in message:

        total = db.session.query(func.sum(Expense.amount))\
            .filter_by(user_id=current_user.id, category="Food").scalar()

        return {"reply": f"You spent ₹{total or 0} on food"}
    
    elif "transport" in message:
        total = db.session.query(func.sum(Expense.amount))\
            .filter_by(user_id=current_user.id, category="Transport").scalar()
        return {"reply": f"You spent ₹{total or 0} on transport"}
    
    elif "month" in message:
        today = date.today()
        total = db.session.query(func.sum(Expense.amount))\
            .filter_by(user_id=current_user.id)\
                .filter(func.strftime('%Y-%m', Expense.date) == today.strftime('%Y-%m')).scalar()
        return {"reply": f"You spent ₹{total or 0} this month"}
    
    elif "highest" in message:
        exp = Expense.query.filter_by(user_id=current_user.id)\
            .order_by(Expense.amount.desc()).first()
        if exp:
            return {"reply": f"Your highest expense was ₹{exp.amount} on {exp.description}"}
        return {"reply": "No expenses found"}

    else:
        prompt = f"""You are an AI assistant for an expense tracker app.
        The user is asking a question about their expenses.
        User question:
        {message}
        Answer briefly and clearly.
        """

        response = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}]
        )

        reply = response.choices[0].message.content
        return {"reply": reply}
    
    
# ---------------- RUN SERVER ----------------

if __name__ == "__main__":
    app.run(debug=True, port=4848)