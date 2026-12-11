import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from bson import ObjectId
from database import forms_collection, options_collection, questions_collection

logger = logging.getLogger(__name__)


def _to_public(doc: Dict[str, Any], *, is_form: bool = False) -> Dict[str, Any]:
    oid = doc.pop("_id")
    if is_form:
        if not doc.get("version"):
            doc["version"] = "1.0.0"
        if not doc.get("created_at"):
            try:
                doc["created_at"] = oid.generation_time.isoformat()
            except Exception:
                pass
    doc["id"] = str(oid)
    return doc


def _stamp(docs: List[Dict[str, Any]], form_id: str) -> None:
    for d in docs:
        d["form_id"] = form_id
        d["_id"] = ObjectId()


class DatabaseService:
    async def save_form(self, form_data: Dict[str, Any]) -> str:
        form_data.pop("id", None)
        form_data["_id"] = ObjectId()
        return str((await forms_collection.insert_one(form_data)).inserted_id)

    async def save_questions(self, questions: List[Dict[str, Any]], form_id: str) -> List[str]:
        if not questions:
            return []
        _stamp(questions, form_id)
        return [str(i) for i in (await questions_collection.insert_many(questions, ordered=False)).inserted_ids]

    async def save_options(self, options: List[Dict[str, Any]], form_id: str) -> List[str]:
        if not options:
            return []
        _stamp(options, form_id)
        return [str(i) for i in (await options_collection.insert_many(options, ordered=False)).inserted_ids]

    async def save_form_bundle(
        self, form_data: Dict[str, Any], questions: List[Dict[str, Any]], options: List[Dict[str, Any]]
    ) -> Tuple[str, List[str], List[str]]:
        form_data.pop("id", None)
        oid = ObjectId()
        form_data["_id"] = oid
        form_id = str(oid)
        _stamp(questions, form_id)
        _stamp(options, form_id)
        tasks = [forms_collection.insert_one(form_data)]
        if questions:
            tasks.append(questions_collection.insert_many(questions, ordered=False))
        if options:
            tasks.append(options_collection.insert_many(options, ordered=False))
        try:
            res = await asyncio.gather(*tasks)
        except Exception:
            await self.delete_form(form_id)
            raise
        idx = 1
        q_ids = [str(i) for i in res[idx].inserted_ids] if questions else []
        if questions:
            idx += 1
        o_ids = [str(i) for i in res[idx].inserted_ids] if options else []
        return form_id, q_ids, o_ids

    async def get_form_by_id(self, form_id: str) -> Optional[Dict[str, Any]]:
        try:
            doc = await forms_collection.find_one({"_id": ObjectId(form_id)})
            return _to_public(doc, is_form=True) if doc else None
        except Exception as e:
            logger.error("Error getting form: %s", e)
            return None

    async def get_questions_by_form_id(self, form_id: str) -> List[Dict[str, Any]]:
        try:
            proj = {"_id": 1, "form_id": 1, "order": 1, "title": 1, "view_sequence": 1, "input_type": 1}
            return [_to_public(d) for d in await questions_collection.find({"form_id": form_id}, proj).batch_size(10000).to_list(length=None)]
        except Exception as e:
            logger.error("Error getting questions: %s", e)
            return []

    async def get_options_by_form_id(self, form_id: str) -> List[Dict[str, Any]]:
        try:
            proj = {"_id": 1, "form_id": 1, "order": 1, "option_id": 1, "label": 1}
            return [_to_public(d) for d in await options_collection.find({"form_id": form_id}, proj).batch_size(10000).to_list(length=None)]
        except Exception as e:
            logger.error("Error getting options: %s", e)
            return []

    async def get_form_preview(self, form_id: str, offset: int = 0, limit: int = 100) -> Optional[Dict[str, Any]]:
        try:
            oid = ObjectId(form_id)
        except Exception:
            return None
        try:
            q_proj = {"_id": 1, "form_id": 1, "order": 1, "title": 1, "view_sequence": 1, "input_type": 1}
            o_proj = {"_id": 1, "form_id": 1, "order": 1, "option_id": 1, "label": 1}
            form_doc, q_count, o_count, q_docs = await asyncio.gather(
                forms_collection.find_one({"_id": oid}),
                questions_collection.count_documents({"form_id": form_id}),
                options_collection.count_documents({"form_id": form_id}),
                questions_collection.find({"form_id": form_id}, q_proj).sort("order", 1).skip(offset).limit(limit).to_list(length=limit),
            )
            if not form_doc:
                return None
            questions = [_to_public(d) for d in q_docs]
            orders = [q["order"] for q in questions if "order" in q]
            if orders:
                o_docs = await options_collection.find(
                    {"form_id": form_id, "order": {"$in": orders}}, o_proj
                ).sort([("order", 1), ("option_id", 1)]).to_list(length=None)
                options = [_to_public(d) for d in o_docs]
            else:
                options = []
            return {
                "form": _to_public(form_doc, is_form=True),
                "questions": questions,
                "options": options,
                "questions_count": q_count,
                "options_count": o_count,
                "offset": offset,
                "limit": limit,
            }
        except Exception as e:
            logger.error("Error getting form preview: %s", e)
            return None

    async def get_all_forms(self) -> List[Dict[str, Any]]:
        try:
            docs = await forms_collection.find().sort("created_at", -1).to_list(length=10000)
            return [_to_public(d, is_form=True) for d in docs]
        except Exception as e:
            logger.error("Error getting forms: %s", e)
            return []

    async def delete_form_with_counts(self, form_id: str) -> Tuple[bool, int, int]:
        try:
            fr, qr, or_ = await asyncio.gather(
                forms_collection.delete_one({"_id": ObjectId(form_id)}),
                questions_collection.delete_many({"form_id": form_id}),
                options_collection.delete_many({"form_id": form_id}),
            )
            return fr.deleted_count > 0, qr.deleted_count, or_.deleted_count
        except Exception as e:
            logger.error("Error deleting form: %s", e)
            return False, 0, 0

    async def delete_form(self, form_id: str) -> bool:
        return (await self.delete_form_with_counts(form_id))[0]

    async def delete_all_forms(self) -> dict:
        try:
            fr, qr, or_ = await asyncio.gather(
                forms_collection.delete_many({}),
                questions_collection.delete_many({}),
                options_collection.delete_many({}),
            )
            return {"forms": fr.deleted_count, "questions": qr.deleted_count, "options": or_.deleted_count}
        except Exception as e:
            logger.error("Error deleting all forms: %s", e)
            return {}

    async def update_form(self, form_id: str, form_data: Dict[str, Any], questions: List[Dict[str, Any]], options: List[Dict[str, Any]]) -> bool:
        try:
            form_data.pop("id", None)
            await asyncio.gather(
                forms_collection.update_one({"_id": ObjectId(form_id)}, {"$set": form_data}),
                questions_collection.delete_many({"form_id": form_id}),
                options_collection.delete_many({"form_id": form_id}),
            )
            await asyncio.gather(self.save_questions(questions, form_id), self.save_options(options, form_id))
            return True
        except Exception as e:
            logger.error("Error updating form: %s", e)
            return False

    async def update_form_and_return(
        self, form_id: str, form_data: Dict[str, Any], questions: List[Dict[str, Any]], options: List[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if not await self.update_form(form_id, form_data, questions, options):
            return None
        form_out = {**form_data, "id": form_id}
        form_out.pop("_id", None)
        q_out = [{**{k: v for k, v in q.items() if k != "_id"}, **({"id": str(q["_id"])} if "_id" in q else {})} for q in questions]
        o_out = [{**{k: v for k, v in o.items() if k != "_id"}, **({"id": str(o["_id"])} if "_id" in o else {})} for o in options]
        return {"form": form_out, "questions": q_out, "options": o_out, "questions_count": len(q_out), "options_count": len(o_out)}
