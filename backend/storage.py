import os
from pathlib import Path

from sqlalchemy import JSON, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    imported: Mapped[dict] = mapped_column(JSON, default=dict)
    manual: Mapped[dict] = mapped_column(JSON, default=dict)
    scenarios: Mapped[list] = mapped_column(JSON, default=list)
    versions: Mapped[list] = mapped_column(JSON, default=list)


class Record(Base):
    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


path = Path(os.getenv("ACADEMIC_DATABASE", "data/academic.db"))
path.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine("sqlite:///" + path.as_posix())
Session = sessionmaker(engine, expire_on_commit=False)


def put(db, key, value):
    db.merge(Record(id=key, value=value))


def read(db, key, default=None):
    row = db.get(Record, key)
    return row.value if row else default
