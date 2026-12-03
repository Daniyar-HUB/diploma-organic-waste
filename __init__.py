"""AgroCycle — органикалық қалдықтарды ұтымды пайдалану мақсатында қоғамдық
тамақтану кәсіпорындары мен фермер қожалықтарының өзара әрекеттесуіне
арналған цифрлық платформа.
"""
import os

from flask import Flask

from . import db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("AGROCYCLE_SECRET_KEY", "dev-change-me"),
        DATABASE=os.path.join(app.instance_path, "agrocycle.sqlite3"),
        # Полигонға бармаған 1 кг органикалық қалдыққа шаққандағы шартты CO2-эквивалент, кг.
        # Нақты мән таңдалған әдістемеге сәйкес баптауда өзгертіледі.
        CO2_FACTOR=float(os.environ.get("AGROCYCLE_CO2_FACTOR", "0.5")),
    )
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    with app.app_context():
        db.ensure_schema()

    from .auth import bp as auth_bp
    from .views import bp as views_bp
    from .api import bp as api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(views_bp)
    app.register_blueprint(api_bp)

    @app.template_filter("kg")
    def _kg(v):
        v = float(v or 0)
        return f"{v:,.0f}".replace(",", " ") + " кг" if v >= 100 else f"{v:g} кг"

    @app.template_filter("dt")
    def _dt(v):
        return (v or "").replace("T", " ")[:16]

    return app
