import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from bson import ObjectId
from database import forms_collection, options_collection, questions_collection

logger = logging.getLogger(__name__)


class DatabaseService:
    async def save_form(self, form_data: Dict[str, Any]) -> str:
        """Save form metadata to database."""
        try:
            form_data.pop("id", None)
            form_data["_id"] = ObjectId()
            result = await forms_collection.insert_one(form_data)
            logger.info(f"Form saved with ID: {result.inserted_id}")
            return str(result.inserted_id)
        except Exception as e:
            logger.error(f"Error saving form: {e}")
            raise e

    async def save_questions(self, questions: List[Dict[str, Any]], form_id: str) -> List[str]:
        """Save questions to database."""
        try:
            if not questions:
                return []
            for question in questions:
                question["form_id"] = form_id
                question["_id"] = ObjectId()
            result = await questions_collection.insert_many(questions, ordered=False)
            logger.info(f"Saved {len(questions)} questions for form {form_id}")
            return [str(oid) for oid in result.inserted_ids]
        except Exception as e:
            logger.error(f"Error saving questions: {e}")
            raise e

    async def save_options(self, options: List[Dict[str, Any]], form_id: str) -> List[str]:
        """Save answer options to database."""
        try:
            if not options:
                return []
            for option in options:
                option["form_id"] = form_id
                option["_id"] = ObjectId()
            result = await options_collection.insert_many(options, ordered=False)
            logger.info(f"Saved {len(options)} options for form {form_id}")
            return [str(oid) for oid in result.inserted_ids]
        except Exception as e:
            logger.error(f"Error saving options: {e}")
            raise e

    async def save_form_bundle(
        self,
        form_data: Dict[str, Any],
        questions: List[Dict[str, Any]],
        options: List[Dict[str, Any]],
    ) -> Tuple[str, List[str], List[str]]:
        """Insert form, questions, and options concurrently in a single RTT."""
        form_data.pop("id", None)
        form_oid = ObjectId()
        form_data["_id"] = form_oid
        form_id = str(form_oid)

        for q in questions:
            q["form_id"] = form_id
            q["_id"] = ObjectId()
        for o in options:
            o["form_id"] = form_id
            o["_id"] = ObjectId()

        tasks = [forms_collection.insert_one(form_data)]
        if questions:
            tasks.append(questions_collection.insert_many(questions, ordered=False))
        if options:
            tasks.append(options_collection.insert_many(options, ordered=False))

        try:
            results = await asyncio.gather(*tasks)
        except Exception as e:
            logger.error(f"Error saving form bundle {form_id}: {e}")
            try:
                await self.delete_form(form_id)
            except Exception:
                pass
            raise e

        idx = 1
        question_ids: List[str] = []
        option_ids: List[str] = []
        if questions:
            question_ids = [str(oid) for oid in results[idx].inserted_ids]
            idx += 1
        if options:
            option_ids = [str(oid) for oid in results[idx].inserted_ids]

        return form_id, question_ids, option_ids

    async def get_form_by_id(self, form_id: str) -> Optional[Dict[str, Any]]:
        """Get form by ID."""
        try:
            form = await forms_collection.find_one({"_id": ObjectId(form_id)})
            if form:
                if "version" not in form or form["version"] in (None, ""):
                    form["version"] = "1.0.0"
                if "created_at" not in form or form["created_at"] in (None, ""):
                    try:
                        form["created_at"] = form["_id"].generation_time.isoformat()
                    except Exception:
                        pass
                form["id"] = str(form["_id"])
                del form["_id"]
            return form
        except Exception as e:
            logger.error(f"Error getting form: {e}")
            return None

    async def get_questions_by_form_id(self, form_id: str) -> List[Dict[str, Any]]:
        """Get all questions for a form."""
        try:
            questions = await questions_collection.find({"form_id": form_id}).to_list(length=10000)
            for question in questions:
                question["id"] = str(question["_id"])
                del question["_id"]
            return questions
        except Exception as e:
            logger.error(f"Error getting questions: {e}")
            return []

    async def get_options_by_form_id(self, form_id: str) -> List[Dict[str, Any]]:
        """Get all options for a form."""
        try:
            options = await options_collection.find({"form_id": form_id}).to_list(length=10000)
            for option in options:
                option["id"] = str(option["_id"])
                del option["_id"]
            return options
        except Exception as e:
            logger.error(f"Error getting options: {e}")
            return []

    async def get_all_forms(self) -> List[Dict[str, Any]]:
        """Get all forms, sorted by created_at descending."""
        try:
            forms = await forms_collection.find().sort("created_at", -1).to_list(length=10000)
            for form in forms:
                if "version" not in form or form["version"] in (None, ""):
                    form["version"] = "1.0.0"
                if "created_at" not in form or form["created_at"] in (None, ""):
                    try:
                        form["created_at"] = form["_id"].generation_time.isoformat()
                    except Exception:
                        pass
                form["id"] = str(form["_id"])
                del form["_id"]
            return forms
        except Exception as e:
            logger.error(f"Error getting all forms: {e}")
            return []

    async def delete_form_with_counts(self, form_id: str) -> Tuple[bool, int, int]:
        """Delete form and related questions/options in a single parallel RTT."""
        try:
            form_result, questions_result, options_result = await asyncio.gather(
                forms_collection.delete_one({"_id": ObjectId(form_id)}),
                questions_collection.delete_many({"form_id": form_id}),
                options_collection.delete_many({"form_id": form_id}),
            )
            logger.info(
                f"Deleted form {form_id} with {questions_result.deleted_count} questions and {options_result.deleted_count} options"
            )
            return (
                form_result.deleted_count > 0,
                questions_result.deleted_count,
                options_result.deleted_count,
            )
        except Exception as e:
            logger.error(f"Error deleting form: {e}")
            return False, 0, 0

    async def delete_form(self, form_id: str) -> bool:
        """Delete form and all related data."""
        deleted, _, _ = await self.delete_form_with_counts(form_id)
        return deleted

    async def delete_all_forms(self) -> dict:
        """Delete all forms and all related data concurrently."""
        try:
            forms_result, questions_result, options_result = await asyncio.gather(
                forms_collection.delete_many({}),
                questions_collection.delete_many({}),
                options_collection.delete_many({}),
            )
            logger.info(
                f"Deleted all forms ({forms_result.deleted_count}), questions ({questions_result.deleted_count}), and options ({options_result.deleted_count})"
            )
            return {
                "forms": forms_result.deleted_count,
                "questions": questions_result.deleted_count,
                "options": options_result.deleted_count,
            }
        except Exception as e:
            logger.error(f"Error deleting all forms: {e}")
            return {}

    async def update_form(
        self,
        form_id: str,
        form_data: Dict[str, Any],
        questions: List[Dict[str, Any]],
        options: List[Dict[str, Any]],
    ) -> bool:
        """Update form metadata, questions, and options by form_id in 2 parallel RTTs."""
        try:
            form_data.pop("id", None)
            await asyncio.gather(
                forms_collection.update_one({"_id": ObjectId(form_id)}, {"$set": form_data}),
                questions_collection.delete_many({"form_id": form_id}),
                options_collection.delete_many({"form_id": form_id}),
            )
            await asyncio.gather(
                self.save_questions(questions, form_id),
                self.save_options(options, form_id),
            )
            logger.info(f"Updated form {form_id} with new metadata, questions, and options")
            return True
        except Exception as e:
            logger.error(f"Error updating form: {e}")
            return False

    async def update_form_and_return(
        self,
        form_id: str,
        form_data: Dict[str, Any],
        questions: List[Dict[str, Any]],
        options: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Update form in 2 parallel RTTs and return response payload without re-querying."""
        ok = await self.update_form(form_id, form_data, questions, options)
        if not ok:
            return None

        form_out = dict(form_data)
        form_out["id"] = form_id
        form_out.pop("_id", None)

        q_out = []
        for q in questions:
            d = dict(q)
            oid = d.pop("_id", None)
            if oid is not None:
                d["id"] = str(oid)
            q_out.append(d)

        o_out = []
        for o in options:
            d = dict(o)
            oid = d.pop("_id", None)
            if oid is not None:
                d["id"] = str(oid)
            o_out.append(d)

        return {
            "form": form_out,
            "questions": q_out,
            "options": o_out,
            "questions_count": len(q_out),
            "options_count": len(o_out),
        }
