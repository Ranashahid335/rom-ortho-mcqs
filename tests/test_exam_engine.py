from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.entities import Category, DifficultyLevel, ExamAttempt, MCQ, McqStatus, User, UserRole
from app.routers.exams import router
from app.utils.deps import get_current_user


class ExaminationEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.session_factory() as db:
            self.user = User(
                full_name="Exam Taker",
                email="exam@example.test",
                password_hash="not-used",
                role=UserRole.READER,
                is_active=True,
            )
            category = Category(
                name="Orthopaedic Trauma",
                slug="orthopaedic-trauma",
                short_code="TRM",
                description="Trauma",
                display_order=1,
            )
            db.add_all([self.user, category])
            db.flush()
            self.category_id = category.id
            db.add_all(
                [
                    MCQ(
                        id="q1",
                        category_id=category.id,
                        question_text="A trauma question asking about a fracture?",
                        options={"A": "Correct", "B": "Incorrect", "C": "Other"},
                        correct_option="A",
                        explanation="The first choice is correct.",
                        reference="Reference 1",
                        difficulty=DifficultyLevel.EASY,
                        status=McqStatus.PUBLISHED,
                        tags=["trauma", "clinical-case"],
                        question_image_url="https://images.example.test/xray.png",
                        option_a_explanation="The stem supports the first choice.",
                    ),
                    MCQ(
                        id="q2",
                        category_id=category.id,
                        question_text="A second trauma question asking about a fracture?",
                        options={"A": "Incorrect", "B": "Correct"},
                        correct_option="B",
                        explanation="The second choice is correct.",
                        difficulty=DifficultyLevel.MEDIUM,
                        status=McqStatus.PUBLISHED,
                        tags=["trauma"],
                    ),
                    MCQ(
                        id="q3",
                        category_id=category.id,
                        question_text="A third trauma question asking about a fracture?",
                        options={"A": "Correct", "B": "Incorrect"},
                        correct_option="A",
                        difficulty=DifficultyLevel.HARD,
                        status=McqStatus.PUBLISHED,
                        tags=["trauma"],
                    ),
                ]
            )
            db.commit()
            self.user_id = self.user.id

        app = FastAPI()
        app.include_router(router)

        def db_override():
            with self.session_factory() as db:
                yield db

        def user_override():
            with self.session_factory() as db:
                return db.get(User, self.user_id)

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = user_override
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_formal_exam_hides_answers_snapshots_and_scores_negative_marking(self) -> None:
        started = self.client.post(
            "/api/exams/start",
            json={
                "exam_type": "timed",
                "title": "Trauma Board Review",
                "category_ids": [self.category_id],
                "question_count": 2,
                "duration_minutes": 20,
                "negative_marking_enabled": True,
                "negative_marking_value": 0.5,
            },
        )
        self.assertEqual(started.status_code, 201, started.text)
        data = started.json()
        self.assertEqual(data["title"], "Trauma Board Review")
        self.assertNotIn("correct_option", data["questions"][0])
        self.assertNotIn("option_explanations", data["questions"][0])
        self.assertEqual(set(data["questions"][0]["option_order"]), set(data["questions"][0]["options"]))

        questions = data["questions"]
        first = questions[0]
        correct = {"q1": "A", "q2": "B", "q3": "A"}[first["id"]]
        selected = "B" if correct == "A" else "A"
        invalid = self.client.patch(
            f"/api/exams/{data['attempt_id']}/answer",
            json={"mcq_id": first["id"], "selected_option": "Z"},
        )
        self.assertEqual(invalid.status_code, 400)
        self.client.patch(
            f"/api/exams/{data['attempt_id']}/answer",
            json={"mcq_id": first["id"], "selected_option": selected},
        )
        second = questions[1]
        second_correct = {"q1": "A", "q2": "B", "q3": "A"}[second["id"]]
        self.client.patch(
            f"/api/exams/{data['attempt_id']}/answer",
            json={"mcq_id": second["id"], "selected_option": second_correct},
        )

        result_response = self.client.post(
            f"/api/exams/{data['attempt_id']}/submit",
            json={"time_spent_seconds": 36000},
        )
        self.assertEqual(result_response.status_code, 200, result_response.text)
        result = result_response.json()
        self.assertEqual(result["correct_count"], 1)
        self.assertEqual(result["incorrect_count"], 1)
        self.assertEqual(result["unattempted_count"], 0)
        self.assertEqual(result["total_score"], 0.5)
        self.assertLess(result["time_spent_seconds"], 36000)
        self.assertEqual(len(result["subject_breakdown"]), 1)
        self.assertTrue(result["review"][0]["question_text"])
        self.assertIn("A", result["review"][0]["option_explanations"])

        repeated = self.client.post(
            f"/api/exams/{data['attempt_id']}/submit",
            json={"time_spent_seconds": 0},
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["total_score"], result["total_score"])

    def test_practice_feedback_and_image_filter(self) -> None:
        started = self.client.post(
            "/api/exams/start",
            json={"exam_type": "practice", "question_count": 10},
        )
        self.assertEqual(started.status_code, 201, started.text)
        question = started.json()["questions"][0]
        self.assertNotIn("correct_option", question)
        feedback = self.client.patch(
            f"/api/exams/{started.json()['attempt_id']}/answer",
            json={"mcq_id": question["id"], "selected_option": "A"},
        )
        self.assertEqual(feedback.status_code, 200, feedback.text)
        self.assertIn("correct_option", feedback.json())
        self.assertIn("is_correct", feedback.json())
        self.assertIn("option_explanations", feedback.json())

        image_exam = self.client.post(
            "/api/exams/start",
            json={"exam_type": "image_based", "question_count": 10},
        )
        self.assertEqual(image_exam.status_code, 201, image_exam.text)
        self.assertEqual(
            [question["id"] for question in image_exam.json()["questions"]],
            ["q1"],
        )

    def test_custom_exams_can_exclude_attempted_questions(self) -> None:
        started = self.client.post(
            "/api/exams/start",
            json={"exam_type": "full_mock", "question_count": 1},
        )
        self.assertEqual(started.status_code, 201, started.text)
        question = started.json()["questions"][0]
        self.client.patch(
            f"/api/exams/{started.json()['attempt_id']}/answer",
            json={"mcq_id": question["id"], "selected_option": "A"},
        )
        self.client.post(
            f"/api/exams/{started.json()['attempt_id']}/submit",
            json={"time_spent_seconds": 1},
        )

        unseen = self.client.post(
            "/api/exams/start",
            json={
                "exam_type": "random",
                "question_count": 10,
                "include_attempted": False,
            },
        )
        self.assertEqual(unseen.status_code, 201, unseen.text)
        self.assertNotIn(question["id"], [item["id"] for item in unseen.json()["questions"]])

    def test_formal_mode_cannot_be_downgraded_to_practice_and_expiry_is_server_enforced(self) -> None:
        started = self.client.post(
            "/api/exams/start",
            json={
                "mode": "practice",
                "exam_type": "timed",
                "question_count": 1,
                "duration_minutes": 1,
            },
        )
        self.assertEqual(started.status_code, 201, started.text)
        data = started.json()
        self.assertEqual(data["mode"], "mock")
        question = data["questions"][0]
        feedback = self.client.patch(
            f"/api/exams/{data['attempt_id']}/answer",
            json={"mcq_id": question["id"], "selected_option": "A"},
        )
        self.assertNotIn("correct_option", feedback.json())

        with self.session_factory() as db:
            attempt = db.get(ExamAttempt, data["attempt_id"])
            attempt.started_at = datetime.now(timezone.utc) - timedelta(minutes=2)
            db.commit()

        expired = self.client.get(f"/api/exams/{data['attempt_id']}")
        self.assertEqual(expired.status_code, 200, expired.text)
        self.assertEqual(expired.json()["status"], "completed")
        late_answer = self.client.patch(
            f"/api/exams/{data['attempt_id']}/answer",
            json={"mcq_id": question["id"], "selected_option": "B"},
        )
        self.assertEqual(late_answer.status_code, 409)


if __name__ == "__main__":
    unittest.main()
