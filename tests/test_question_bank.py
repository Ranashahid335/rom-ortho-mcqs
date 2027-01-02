from __future__ import annotations

import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.entities import Category, DifficultyLevel, MCQ, McqStatus, User, UserRole
from app.routers import categories, dashboard_v2, mcqs
from app.utils.deps import get_current_user, get_optional_user


class AdvancedQuestionBankTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.session_factory() as db:
            self.users = {
                role: User(
                    full_name=role.value.replace("_", " ").title(),
                    email=f"{role.value}@example.test",
                    password_hash="not-used",
                    role=role,
                    is_active=True,
                )
                for role in (UserRole.READER, UserRole.AUTHORIZED_EDITOR, UserRole.SUPER_ADMIN)
            }
            category = Category(
                name="Orthopaedic Trauma",
                slug="orthopaedic-trauma",
                short_code="TRM",
                description="Trauma",
                display_order=1,
            )
            db.add_all([*self.users.values(), category])
            db.commit()
            self.category_id = category.id
            self.user_ids = {role: user.id for role, user in self.users.items()}
        self.role = UserRole.READER
        app = FastAPI()
        app.include_router(categories.router)
        app.include_router(dashboard_v2.router)
        app.include_router(mcqs.router)

        def db_override():
            with self.session_factory() as db:
                yield db

        def current_user_override():
            with self.session_factory() as db:
                return db.get(User, self.user_ids[self.role])

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = current_user_override
        app.dependency_overrides[get_optional_user] = current_user_override
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()
        for table_name in getattr(self, "learning_tables_added", set()):
            Base.metadata.remove(Base.metadata.tables[table_name])

    def test_subject_topic_subtopic_creation_is_additive(self) -> None:
        created_subject = self.client.post(
            "/api/categories",
            json={
                "name": "Paediatric Spine",
                "short_code": "PDS",
                "description": "Paediatric spinal conditions",
            },
        )
        self.assertEqual(created_subject.status_code, 403)

        self.role = UserRole.SUPER_ADMIN
        created_subject = self.client.post(
            "/api/categories",
            json={
                "name": "Paediatric Spine",
                "short_code": "PDS",
                "description": "Paediatric spinal conditions",
            },
        )
        self.assertEqual(created_subject.status_code, 201, created_subject.text)
        subject_id = created_subject.json()["id"]
        topic = self.client.post(
            "/api/categories/topics",
            json={"category_id": subject_id, "name": "Deformity"},
        )
        self.assertEqual(topic.status_code, 201, topic.text)
        subtopic = self.client.post(
            "/api/categories/topics",
            json={
                "category_id": subject_id,
                "parent_id": topic.json()["id"],
                "name": "Adolescent scoliosis",
            },
        )
        self.assertEqual(subtopic.status_code, 201, subtopic.text)
        self.assertEqual(
            len(self.client.get("/api/categories").json()),
            2,
            "Existing subjects should remain when new subjects are added.",
        )

    def test_editor_submission_requires_review_and_versions_are_preserved(self) -> None:
        self.role = UserRole.AUTHORIZED_EDITOR
        created = self.client.post(
            "/api/mcqs",
            json={
                "category_id": self.category_id,
                "question_text": "Which classification describes a distal femur fracture?",
                "options": {"A": "AO/OTA", "B": "Garden", "C": "Salter-Harris", "D": "Weber"},
                "correct_option": "A",
                "explanation": "The AO/OTA system describes this fracture.",
                "reference_book": "Orthopaedic Trauma",
                "book_edition": "3rd",
                "chapter_page": "Chapter 18, page 412",
                "exam_source": "Board Examination",
                "exam_year": 2024,
                "author": "Question Author",
                "option_a_explanation": "This classification is used for long-bone fractures.",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        mcq = created.json()
        self.assertEqual(mcq["publication_status"], "pending")
        self.assertEqual(mcq["option_explanations"]["A"], "This classification is used for long-bone fractures.")
        self.assertEqual(len(self.client.get("/api/mcqs/governance/review-queue").json()), 1)

        self.role = UserRole.SUPER_ADMIN
        approved = self.client.post(f"/api/mcqs/{mcq['id']}/review", json={"approved": True})
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["publication_status"], "published")

        listed = self.client.get(
            "/api/mcqs",
            params={"search": "AO/OTA", "reference_search": "Trauma", "exam_year": 2024},
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 1)

        self.role = UserRole.AUTHORIZED_EDITOR
        updated = self.client.put(
            f"/api/mcqs/{mcq['id']}",
            json={"subtopic": "Distal femur"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["publication_status"], "pending")
        versions = self.client.get(f"/api/mcqs/{mcq['id']}/versions")
        self.assertEqual(versions.status_code, 200, versions.text)
        self.assertEqual(len(versions.json()), 3)
        self.assertEqual(versions.json()[-1]["snapshot"]["subtopic"], None)

    def test_student_report_workflow(self) -> None:
        self.role = UserRole.SUPER_ADMIN
        created = self.client.post(
            "/api/mcqs",
            json={
                "category_id": self.category_id,
                "question_text": "Which fracture classification is used for ankle injuries?",
                "options": {"A": "Weber", "B": "Garden"},
                "correct_option": "A",
                "publication_status": "published",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        mcq_id = created.json()["id"]
        self.role = UserRole.READER
        report = self.client.post(
            f"/api/mcqs/{mcq_id}/reports",
            json={"reason": "incorrect_answer", "details": "Please review the answer."},
        )
        self.assertEqual(report.status_code, 201, report.text)
        self.role = UserRole.AUTHORIZED_EDITOR
        reports = self.client.get("/api/mcqs/governance/reports")
        self.assertEqual(reports.status_code, 200, reports.text)
        self.assertEqual(len(reports.json()), 1)
        resolved = self.client.patch(
            f"/api/mcqs/governance/reports/{report.json()['id']}",
            json={"status": "resolved", "resolution": "Answer verified and corrected."},
        )
        self.assertEqual(resolved.status_code, 200, resolved.text)

    def test_practice_answers_return_option_rationales_after_selection(self) -> None:
        self.role = UserRole.SUPER_ADMIN
        created = self.client.post(
            "/api/mcqs",
            json={
                "category_id": self.category_id,
                "question_text": "Which classification is commonly used for ankle fractures?",
                "options": {"A": "Weber", "B": "Garden"},
                "correct_option": "A",
                "option_a_explanation": "It classifies fractures by syndesmotic level.",
                "publication_status": "published",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        mcq_id = created.json()["id"]

        invalid = self.client.post(
            "/api/mcqs/practice-answer",
            json={"mcq_id": mcq_id, "selected_option": "Z"},
        )
        self.assertEqual(invalid.status_code, 400, invalid.text)

        answered = self.client.post(
            "/api/mcqs/practice-answer",
            json={"mcq_id": mcq_id, "selected_option": "A"},
        )
        self.assertEqual(answered.status_code, 200, answered.text)
        self.assertEqual(
            answered.json()["option_explanations"]["A"],
            "It classifies fractures by syndesmotic level.",
        )

    def test_revision_queue_returns_only_queued_mcqs_in_newest_order(self) -> None:
        tables_before_learning_import = set(Base.metadata.tables)
        from app.models.learning import UserMcqSpacedRepetition

        self.learning_tables_added = set(Base.metadata.tables) - tables_before_learning_import
        UserMcqSpacedRepetition.__table__.create(self.engine)
        with self.session_factory() as db:
            other_category = Category(
                name="Orthopaedic Spine",
                slug="orthopaedic-spine",
                short_code="SPN",
                description="Spine",
                display_order=2,
            )
            db.add(other_category)
            db.flush()
            mcqs_to_queue = [
                MCQ(
                    id=mcq_id,
                    category_id=self.category_id,
                    question_text=f"Revision question {mcq_id}?",
                    options={"A": "Correct", "B": "Incorrect"},
                    correct_option="A",
                    difficulty=DifficultyLevel.EASY,
                    status=McqStatus.PUBLISHED,
                )
                for mcq_id in ("revision-older", "revision-newer")
            ]
            unqueued_mcq = MCQ(
                id="revision-unqueued",
                category_id=other_category.id,
                question_text="An unrelated unqueued question?",
                options={"A": "Correct", "B": "Incorrect"},
                correct_option="A",
                difficulty=DifficultyLevel.EASY,
                status=McqStatus.PUBLISHED,
            )
            db.add_all([*mcqs_to_queue, unqueued_mcq])
            db.flush()
            db.add(
                UserMcqSpacedRepetition(
                    user_id=self.user_ids[UserRole.AUTHORIZED_EDITOR],
                    mcq_id=unqueued_mcq.id,
                    next_review_at=mcqs_to_queue[0].created_at,
                )
            )
            db.commit()

        older_id, newer_id = (mcq.id for mcq in mcqs_to_queue)
        for mcq_id in (older_id, newer_id):
            queued = self.client.post(f"/api/dashboard/revision-queue/{mcq_id}")
            self.assertEqual(queued.status_code, 200, queued.text)
            self.assertEqual(queued.json()["mcq_id"], mcq_id)

        response = self.client.get(
            "/api/mcqs/practice-session",
            params={
                "mode": "revision",
                "category_ids": str(other_category.id),
                "count": 10,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual([item["id"] for item in data["items"]], [newer_id, older_id])
        self.assertEqual(data["total"], 2)
        self.assertIn("correct_option", data["items"][0])
        self.assertIn("explanation", data["items"][0])
        self.assertIn("category_name", data["items"][0])


if __name__ == "__main__":
    unittest.main()
