from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models.entities import (
    AuditLog,
    Bookmark,
    Category,
    DifficultyLevel,
    ExamAnswer,
    ExamAttempt,
    MCQ,
    MCQReport,
    MCQVersion,
    McqSource,
    McqSourceSection,
    McqStatus,
    PdfUpload,
    PracticeRecord,
    Topic,
    User,
    UserRole,
)
from app.routers import categories, dashboard_v2, mcqs, pdf_upload, sources
from app.seed import SOURCE_SECTIONS, seed_source_references
from app.utils.deps import get_current_user, get_optional_user


class AdvancedQuestionBankTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.db_tables = [
            User.__table__,
            Category.__table__,
            Topic.__table__,
            McqSource.__table__,
            McqSourceSection.__table__,
            MCQ.__table__,
            ExamAttempt.__table__,
            ExamAnswer.__table__,
            MCQVersion.__table__,
            MCQReport.__table__,
            Bookmark.__table__,
            PracticeRecord.__table__,
            PdfUpload.__table__,
            AuditLog.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=self.db_tables)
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
        app.include_router(pdf_upload.router)
        app.include_router(sources.router)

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
        if getattr(self, "learning_table", None) is not None:
            self.learning_table.drop(self.engine)
        Base.metadata.drop_all(self.engine, tables=self.db_tables)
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

        self.learning_table = UserMcqSpacedRepetition.__table__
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
        self.assertTrue(data["items"][0]["in_revision"])

        other_users_item = self.client.delete(
            "/api/dashboard/revision-queue/revision-unqueued"
        )
        self.assertEqual(other_users_item.status_code, 200, other_users_item.text)
        with self.session_factory() as db:
            from app.models.learning import UserMcqSpacedRepetition

            other_users_queue_entry = db.scalars(
                select(UserMcqSpacedRepetition).where(
                    UserMcqSpacedRepetition.user_id
                    == self.user_ids[UserRole.AUTHORIZED_EDITOR],
                    UserMcqSpacedRepetition.mcq_id == "revision-unqueued",
                )
            ).first()
            self.assertIsNotNone(other_users_queue_entry)

        removed = self.client.delete(f"/api/dashboard/revision-queue/{newer_id}")
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertFalse(removed.json()["in_revision"])
        standard_session = self.client.get(
            "/api/mcqs/practice-session",
            params={"mode": "all", "category_ids": str(self.category_id), "count": 10},
        )
        self.assertEqual(standard_session.status_code, 200, standard_session.text)
        revision_states = {
            item["id"]: item["in_revision"] for item in standard_session.json()["items"]
        }
        self.assertFalse(revision_states[newer_id])
        self.assertTrue(revision_states[older_id])

    def test_pdf_import_rejects_unmatched_category_and_keeps_each_image_on_its_mcq(self) -> None:
        self.role = UserRole.AUTHORIZED_EDITOR
        with self.session_factory() as db:
            upload = PdfUpload(
                filename="review.pdf",
                file_size_bytes=100,
                uploaded_by=self.user_ids[UserRole.AUTHORIZED_EDITOR],
                status="completed",
            )
            db.add(upload)
            db.commit()
            upload_id = upload.id

        base_item = {
            "category_id": self.category_id,
            "question_text": "Which option best identifies the first fracture pattern?",
            "options": {"A": "Pattern one", "B": "Pattern two"},
            "correct_option": "A",
            "status": "published",
            "selected": True,
            "question_image_url": "https://images.example.test/question-one.png",
        }
        invalid_category = {**base_item, "category_id": 999}
        invalid = self.client.post(
            "/api/pdf/import",
            json={"upload_id": upload_id, "items": [invalid_category]},
        )
        self.assertEqual(invalid.status_code, 422, invalid.text)
        self.assertIn("row 1", invalid.json()["detail"])
        self.assertIn("category_id 999", invalid.json()["detail"])

        second_item = {
            **base_item,
            "question_text": "Which option best identifies the second fracture pattern?",
            "question_image_url": "https://images.example.test/question-two.png",
            "explanation_image_url": "https://images.example.test/explanation-two.png",
        }
        imported = self.client.post(
            "/api/pdf/import",
            json={"upload_id": upload_id, "items": [base_item, second_item]},
        )
        self.assertEqual(imported.status_code, 201, imported.text)
        self.assertEqual(imported.json()["imported_count"], 2)

        with self.session_factory() as db:
            mcqs_by_question = {
                mcq.question_text: mcq
                for mcq in db.query(MCQ)
                .filter(MCQ.question_text.in_([
                    base_item["question_text"],
                    second_item["question_text"],
                ]))
                .all()
            }
        first = mcqs_by_question[base_item["question_text"]]
        second = mcqs_by_question[second_item["question_text"]]
        self.assertEqual(first.question_image_url, base_item["question_image_url"])
        self.assertIsNone(first.explanation_image_url)
        self.assertEqual(second.question_image_url, second_item["question_image_url"])
        self.assertEqual(second.explanation_image_url, second_item["explanation_image_url"])

    def test_source_seed_is_idempotent_and_source_management_is_super_admin_only(self) -> None:
        with self.session_factory() as db:
            seed_source_references(db)
            seed_source_references(db)
            for name, section_names in SOURCE_SECTIONS.items():
                source = db.scalar(select(McqSource).where(McqSource.name == name))
                self.assertIsNotNone(source)
                sections = db.scalars(
                    select(McqSourceSection)
                    .where(McqSourceSection.source_id == source.id)
                    .order_by(McqSourceSection.sort_order)
                ).all()
                self.assertEqual([section.name for section in sections], section_names)
                self.assertEqual([section.sort_order for section in sections], list(range(1, len(section_names) + 1)))

        forbidden = self.client.post("/api/sources", json={"name": "Custom Reference"})
        self.assertEqual(forbidden.status_code, 403, forbidden.text)
        self.role = UserRole.SUPER_ADMIN
        created = self.client.post(
            "/api/sources",
            json={"name": "Custom Reference", "code": "CUSTOM", "description": "A test source"},
        )
        self.assertEqual(created.status_code, 201, created.text)
        section = self.client.post(
            f"/api/sources/{created.json()['id']}/sections",
            json={"name": "Trauma", "sort_order": 1},
        )
        self.assertEqual(section.status_code, 201, section.text)
        duplicate = self.client.post(
            f"/api/sources/{created.json()['id']}/sections",
            json={"name": "Trauma", "sort_order": 2},
        )
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        updated_source = self.client.patch(
            f"/api/sources/{created.json()['id']}",
            json={"name": "Custom Reference Updated"},
        )
        self.assertEqual(updated_source.status_code, 200, updated_source.text)
        updated_section = self.client.patch(
            f"/api/sources/sections/{section.json()['id']}",
            json={"name": "Foot & Ankle", "sort_order": 2},
        )
        self.assertEqual(updated_section.status_code, 200, updated_section.text)
        deleted_section = self.client.delete(f"/api/sources/sections/{section.json()['id']}")
        self.assertEqual(deleted_section.status_code, 200, deleted_section.text)
        deleted_source = self.client.delete(f"/api/sources/{created.json()['id']}")
        self.assertEqual(deleted_source.status_code, 200, deleted_source.text)

    def test_pdf_source_autotagging_and_practice_source_filters(self) -> None:
        tables_before_learning_import = set(Base.metadata.tables)
        from app.models.learning import UserMcqSpacedRepetition

        self.learning_table = UserMcqSpacedRepetition.__table__
        self.learning_tables_added = set(Base.metadata.tables) - tables_before_learning_import
        UserMcqSpacedRepetition.__table__.create(self.engine)
        self.role = UserRole.SUPER_ADMIN
        source = self.client.post(
            "/api/sources",
            json={"name": "Orthobullets", "code": "ORTHOBULLETS"},
        )
        self.assertEqual(source.status_code, 201, source.text)
        source_id = source.json()["id"]
        section = self.client.post(
            f"/api/sources/{source_id}/sections",
            json={"name": "Trauma", "sort_order": 1},
        )
        self.assertEqual(section.status_code, 201, section.text)
        section_id = section.json()["id"]
        other_section = self.client.post(
            f"/api/sources/{source_id}/sections",
            json={"name": "Spine", "sort_order": 2},
        )
        self.assertEqual(other_section.status_code, 201, other_section.text)
        with self.session_factory() as db:
            upload = PdfUpload(
                filename="sources.pdf",
                file_size_bytes=100,
                uploaded_by=self.user_ids[UserRole.SUPER_ADMIN],
                status="completed",
            )
            db.add(upload)
            db.commit()
            upload_id = upload.id

        self.role = UserRole.AUTHORIZED_EDITOR
        item = {
            "category_id": None,
            "source_id": source_id,
            "source_section_id": section_id,
            "reference_detail": "Chapter 2, page 17",
            "question_text": "Which option best identifies the source-tagged fracture?",
            "options": {"A": "Pattern one", "B": "Pattern two"},
            "correct_option": "A",
            "status": "published",
            "selected": True,
            "question_image_url": "https://images.example.test/source-question.png",
        }
        imported = self.client.post(
            "/api/pdf/import",
            json={"upload_id": upload_id, "items": [item]},
        )
        self.assertEqual(imported.status_code, 201, imported.text)
        with self.session_factory() as db:
            mcq = db.scalar(select(MCQ).where(MCQ.question_text == item["question_text"]))
            self.assertEqual(mcq.category_id, self.category_id)
            self.assertEqual(mcq.source_id, source_id)
            self.assertEqual(mcq.source_section_id, section_id)
            self.assertIn("Orthobullets", mcq.tags)
            self.assertIn("Trauma", mcq.tags)
            self.assertEqual(mcq.reference_detail, item["reference_detail"])
            self.assertEqual(mcq.question_image_url, item["question_image_url"])

        self.role = UserRole.SUPER_ADMIN
        custom_source = self.client.post("/api/sources", json={"name": "Unmapped Reference"})
        self.assertEqual(custom_source.status_code, 201, custom_source.text)
        custom_section = self.client.post(
            f"/api/sources/{custom_source.json()['id']}/sections",
            json={"name": "Unmapped Topic", "sort_order": 1},
        )
        self.assertEqual(custom_section.status_code, 201, custom_section.text)
        unmapped = self.client.post(
            "/api/pdf/import",
            json={
                "upload_id": upload_id,
                "items": [{
                    **item,
                    "question_text": "Which option belongs to an unmapped source topic?",
                    "source_id": custom_source.json()["id"],
                    "source_section_id": custom_section.json()["id"],
                }],
            },
        )
        self.assertEqual(unmapped.status_code, 422, unmapped.text)
        self.assertIn("Unmapped Topic", unmapped.json()["detail"])

        published = self.client.post(
            "/api/mcqs",
            json={
                "category_id": None,
                "source_id": source_id,
                "source_section_id": section_id,
                "question_text": "Which source-tagged question is published for practice?",
                "options": {"A": "Correct", "B": "Incorrect"},
                "correct_option": "A",
                "publication_status": "published",
            },
        )
        self.assertEqual(published.status_code, 201, published.text)
        self.assertEqual(published.json()["category_id"], self.category_id)
        unrelated = self.client.post(
            "/api/mcqs",
            json={
                "category_id": self.category_id,
                "question_text": "Which question is published without source tagging?",
                "options": {"A": "Correct", "B": "Incorrect"},
                "correct_option": "A",
                "publication_status": "published",
            },
        )
        self.assertEqual(unrelated.status_code, 201, unrelated.text)
        self.role = UserRole.READER
        with self.session_factory() as db:
            practiced_mcq = db.get(MCQ, published.json()["id"])
            db.add_all([
                PracticeRecord(
                    user_id=self.user_ids[UserRole.READER],
                    mcq_id=practiced_mcq.id,
                    category_id=self.category_id,
                    selected_option="B",
                    is_correct=False,
                    answered_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                ),
                PracticeRecord(
                    user_id=self.user_ids[UserRole.READER],
                    mcq_id=practiced_mcq.id,
                    category_id=self.category_id,
                    selected_option="A",
                    is_correct=True,
                    answered_at=datetime.now(timezone.utc),
                ),
            ])
            db.commit()
        by_source = self.client.get(
            "/api/mcqs/practice-session",
            params={"source_id": source_id, "count": 10},
        )
        self.assertEqual(by_source.status_code, 200, by_source.text)
        self.assertEqual([row["id"] for row in by_source.json()["items"]], [published.json()["id"]])
        by_section = self.client.get(
            "/api/mcqs/practice-session",
            params={"source_id": source_id, "source_section_id": section_id, "count": 10},
        )
        self.assertEqual([row["id"] for row in by_section.json()["items"]], [published.json()["id"]])
        by_empty_section = self.client.get(
            "/api/mcqs/practice-session",
            params={"source_id": source_id, "source_section_id": other_section.json()["id"], "count": 10},
        )
        self.assertEqual(by_empty_section.json()["items"], [])
        summary = self.client.get("/api/sources")
        self.assertEqual(summary.status_code, 200, summary.text)
        trauma = next(row for row in summary.json() if row["id"] == source_id)
        self.assertEqual(trauma["total_mcqs"], 1)
        self.assertEqual(trauma["practiced_count"], 1)
        self.assertEqual(trauma["accuracy_percent"], 0.0)
        self.assertEqual(trauma["sections"][0]["total_mcqs"], 1)

    def test_source_section_synonyms_resolve_only_to_configured_categories(self) -> None:
        self.role = UserRole.SUPER_ADMIN
        categories_by_code = {"TRM": self.category_id}
        with self.session_factory() as db:
            for index, code in enumerate(
                ("SPN", "SHL", "KNE", "PED", "JNT", "ARP", "HND", "FNA", "ONC", "BSC", "SPT"),
                start=2,
            ):
                category = Category(
                    name=f"Mapping Category {code}",
                    slug=f"mapping-category-{code.lower()}",
                    short_code=code,
                    description=code,
                    display_order=index,
                )
                db.add(category)
                db.flush()
                categories_by_code[code] = category.id
            upload = PdfUpload(
                filename="source-map.pdf",
                file_size_bytes=100,
                uploaded_by=self.user_ids[UserRole.SUPER_ADMIN],
                status="completed",
            )
            db.add(upload)
            db.commit()
            upload_id = upload.id

        source = self.client.post("/api/sources", json={"name": "Mapping Source"})
        self.assertEqual(source.status_code, 201, source.text)
        expected = {
            "Trauma": "TRM",
            "Spine": "SPN",
            "Shoulder & Elbow": "SHL",
            "Knee & Sports": "KNE",
            "Pediatrics": "PED",
            "Recon": "JNT",
            "Hand": "HND",
            "Hand and Wrist": "HND",
            "Foot & Ankle": "FNA",
            "Foot and Ankle": "FNA",
            "Pathology": "ONC",
            "Oncology": "ONC",
            "Basic Science": "BSC",
            "Anatomy": "BSC",
            "Total Joint Preservation and Arthroplasty": "JNT",
            "Sports Medicine": "SPT",
            "Shoulder and Elbow": "SHL",
        }
        items = []
        expected_by_question = {}
        for index, (section_name, category_code) in enumerate(expected.items(), start=1):
            section = self.client.post(
                f"/api/sources/{source.json()['id']}/sections",
                json={"name": section_name, "sort_order": index},
            )
            self.assertEqual(section.status_code, 201, section.text)
            question = f"Mapped section question {index} verifies category resolution."
            expected_by_question[question] = category_code
            items.append({
                "category_id": None,
                "source_id": source.json()["id"],
                "source_section_id": section.json()["id"],
                "question_text": question,
                "options": {"A": "First", "B": "Second"},
                "correct_option": "A",
                "status": "published",
                "selected": True,
            })

        imported = self.client.post(
            "/api/pdf/import",
            json={"upload_id": upload_id, "items": items},
        )
        self.assertEqual(imported.status_code, 201, imported.text)
        with self.session_factory() as db:
            imported_mcqs = db.scalars(
                select(MCQ).where(MCQ.question_text.in_(expected_by_question))
            ).all()
            resolved = {
                mcq.question_text: db.get(Category, mcq.category_id).short_code
                for mcq in imported_mcqs
            }
        self.assertEqual(resolved, expected_by_question)


if __name__ == "__main__":
    unittest.main()
