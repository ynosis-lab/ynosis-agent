"""Ynosis Agent CLI（PyPI: `ynosis-agent`）。

環境変数:
  YNOSIS_AGENT_API_KEY または AGENT_API_KEY
  YNOSIS_AGENT_API_BASE または AGENT_API_BASE（既定 https://ynosis.jp）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ynosis_agent.client import AgentApiClient, AgentApiError
from ynosis_agent.csv_import import facilities_from_csv
from ynosis_agent.prepare import prepare_parsed_for_save
from ynosis_agent.register_payload import build_register_payload
from ynosis_agent.throttle import (
    DEFAULT_BATCH_CHUNK_COOLDOWN_SECONDS,
    DEFAULT_BATCH_CHUNK_SIZE,
    DEFAULT_OCR_MIN_INTERVAL_SECONDS,
    DEFAULT_REGISTER_MIN_INTERVAL_SECONDS,
    maybe_chunk_cooldown,
    pace,
)
_IMAGE_SUFFIXES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".heic",
    ".heif",
    ".pdf",
}


def _cmd_facilities_csv(args: argparse.Namespace) -> int:
    payloads = facilities_from_csv(args.csv_path)
    if args.dry_run:
        print(json.dumps({"count": len(payloads), "facilities": payloads}, ensure_ascii=False, indent=2))
        return 0
    try:
        result = AgentApiClient().register_facilities_batch(
            payloads,
            continue_on_error=not args.stop_on_error,
        )
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"created={result['created']} updated={result['updated']} failed={result['failed']}",
        file=sys.stderr,
    )
    return 1 if result["failed"] else 0


def _cmd_facility_json(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
    try:
        result = AgentApiClient().register_facility(payload)
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_register(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.json_path).read_text(encoding="utf-8"))
    image_path = args.image
    if payload.get("source_id") is None and image_path is None:
        print("新規源泉の登録には --image で成分表画像を指定してください", file=sys.stderr)
        return 1
    try:
        result = AgentApiClient().register_source(payload, image_path=image_path)
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    params = {
        "q": args.q,
        "prefecture": args.prefecture,
        "area": args.area,
        "onsen_name": args.onsen_name,
        "spring_type": args.spring_type,
        "tags": args.tags,
        "limit": args.limit,
        "skip": args.skip,
        "sort": args.sort,
    }
    try:
        result = AgentApiClient().search_facilities(params)
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_facility_get(args: argparse.Namespace) -> int:
    try:
        result = AgentApiClient().get_facility(args.facility_id)
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _cmd_parse_prompt(args: argparse.Namespace) -> int:
    text = _read_text(args.text_path)
    try:
        result = AgentApiClient().get_parse_prompt(text)
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    out = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(out)
    return 0


def _cmd_parse(args: argparse.Namespace) -> int:
    text = _read_text(args.text_path)
    llm_json = None
    if args.llm_json:
        llm_json = json.loads(args.llm_json.read_text(encoding="utf-8"))
    try:
        result = AgentApiClient().parse_transcript(text, llm_json=llm_json)
    except (AgentApiError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    if args.for_register:
        result = {
            "raw_text": result.get("raw_text") or text,
            "parsed": prepare_parsed_for_save(dict(result.get("parsed") or {})),
        }
    out = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(out)
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    try:
        result = AgentApiClient().analyze_image(args.image_path)
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 1
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(text)
    return 0


def _build_register_payload_from_analyze(
    analyzed: dict,
    *,
    name: str,
    prefecture: str,
    facility_id: int | None,
    extra: dict | None,
) -> dict:
    from ynosis_agent.analyze_register import prepare_register_payload_from_analyze

    return prepare_register_payload_from_analyze(
        analyzed,
        name=name,
        prefecture=prefecture,
        facility_id=facility_id,
        extra=extra,
    )["register_payload"]


def _cmd_register_from_image(args: argparse.Namespace) -> int:
    extra = None
    if args.extra_json:
        extra = json.loads(Path(args.extra_json).read_text(encoding="utf-8"))
    client = AgentApiClient()
    last: float | None = None
    try:
        last = pace(last, args.min_interval_seconds)
        analyzed = client.analyze_image(args.image_path)
        last = pace(last, args.min_interval_seconds)
        payload = _build_register_payload_from_analyze(
            analyzed,
            name=args.name,
            prefecture=args.prefecture,
            facility_id=args.facility_id,
            extra=extra,
        )
        if args.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        result = client.register_source(payload, image_path=args.image_path)
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


_WARNING_INPUT_KEYS = {
    "low_confidence_keys",
    "differing_parsed_keys",
    "warning_custom",
    "ocr_route",
    "source_name_uncertain",
    "source_name_diff",
    "spring_location_uncertain",
    "spring_location_diff",
}


def _warning_kwargs(extra: dict | None) -> dict:
    """手元登録の extra / manifest から低信頼項目を警告へ渡す。"""
    src = extra or {}
    keys = src.get("low_confidence_keys") or src.get("differing_parsed_keys")
    custom = src.get("warning_custom")
    route = src.get("ocr_route")
    return {
        "custom": custom if isinstance(custom, list) else None,
        "ocr_route": route if route in ("vision", "azure_di", "hybrid") else None,
        "differing_parsed_keys": keys if isinstance(keys, list) else None,
        "source_name_diff": bool(src.get("source_name_uncertain") or src.get("source_name_diff")),
        "spring_location_diff": bool(
            src.get("spring_location_uncertain") or src.get("spring_location_diff")
        ),
    }


def _build_register_payload_from_transcript(
    parsed_result: dict,
    *,
    name: str,
    prefecture: str,
    facility_id: int | None,
    source_id: int | None,
    extra: dict | None,
) -> dict:
    raw_parsed = dict(parsed_result.get("parsed") or {})
    payload = build_register_payload(
        raw_parsed,
        name=name,
        prefecture=prefecture,
        raw_text=parsed_result.get("raw_text") or "",
        **_warning_kwargs(extra),
    )
    if facility_id is not None:
        payload["facility_id"] = facility_id
    if source_id is not None:
        payload["source_id"] = source_id
    if extra:
        rest = {key: value for key, value in extra.items() if key not in _WARNING_INPUT_KEYS}
        explicit = rest.pop("registration_warnings", None)
        payload.update(rest)
        if isinstance(explicit, dict):
            payload["registration_warnings"] = {
                **(payload.get("registration_warnings") or {}),
                **explicit,
            }
    return payload


def _cmd_register_from_transcript(args: argparse.Namespace) -> int:
    raw_text = Path(args.text_path).read_text(encoding="utf-8")
    llm_json = None
    if args.llm_json:
        llm_json = json.loads(Path(args.llm_json).read_text(encoding="utf-8"))
    extra = None
    if args.extra_json:
        extra = json.loads(Path(args.extra_json).read_text(encoding="utf-8"))
    client = AgentApiClient()
    last: float | None = None
    try:
        last = pace(last, args.min_interval_seconds)
        parsed_result = client.parse_transcript(raw_text, llm_json=llm_json)
        last = pace(last, args.min_interval_seconds)
        payload = _build_register_payload_from_transcript(
            parsed_result,
            name=args.name,
            prefecture=args.prefecture,
            facility_id=args.facility_id,
            source_id=args.source_id,
            extra=extra,
        )
        if args.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        image_path = args.image_path
        if payload.get("source_id") is None and image_path is None:
            print("新規源泉の登録には --image が必要です", file=sys.stderr)
            return 1
        result = client.register_source(payload, image_path=image_path)
    except (AgentApiError, ValueError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_register_batch(args: argparse.Namespace) -> int:
    manifest = json.loads(Path(args.manifest_path).read_text(encoding="utf-8"))
    items = manifest.get("items") if isinstance(manifest, dict) else manifest
    if not isinstance(items, list) or not items:
        print("manifest に items 配列がありません", file=sys.stderr)
        return 1
    client = AgentApiClient()
    results: list[dict] = []
    last: float | None = None
    failed = 0
    for index, item in enumerate(items):
        maybe_chunk_cooldown(
            index,
            chunk_size=args.chunk_size,
            cooldown_seconds=args.chunk_cooldown_seconds,
        )
        label = item.get("file") or item.get("transcript") or f"index={index}"
        try:
            extra = item.get("extra")
            if item.get("transcript"):
                transcript_path = Path(item["transcript"])
                if not transcript_path.is_file() and item.get("transcript_dir"):
                    transcript_path = Path(item["transcript_dir"]) / item["transcript"]
                raw_text = transcript_path.read_text(encoding="utf-8")
                llm_json = None
                if item.get("llm_json"):
                    llm_json = json.loads(Path(item["llm_json"]).read_text(encoding="utf-8"))
                last = pace(last, args.min_interval_seconds)
                parsed_result = client.parse_transcript(raw_text, llm_json=llm_json)
                last = pace(last, args.min_interval_seconds)
                payload = _build_register_payload_from_transcript(
                    parsed_result,
                    name=item["name"],
                    prefecture=item["prefecture"],
                    facility_id=item.get("facility_id"),
                    source_id=item.get("source_id"),
                    extra=extra,
                )
                image_path = item.get("image")
                if image_path and item.get("image_dir"):
                    image_path = str(Path(item["image_dir"]) / image_path)
                if payload.get("source_id") is None and not image_path:
                    raise ValueError("新規源泉には image が必要です")
                result = client.register_source(
                    payload,
                    image_path=image_path if image_path else None,
                )
            else:
                image_path = Path(item["image"])
                if item.get("image_dir"):
                    image_path = Path(item["image_dir"]) / item["image"]
                last = pace(last, args.min_interval_seconds)
                analyzed = client.analyze_image(image_path)
                last = pace(last, args.min_interval_seconds)
                payload = _build_register_payload_from_analyze(
                    analyzed,
                    name=item["name"],
                    prefecture=item["prefecture"],
                    facility_id=item.get("facility_id"),
                    extra=extra,
                )
                result = client.register_source(payload, image_path=image_path)
            results.append(
                {
                    "index": index,
                    "label": label,
                    "ok": True,
                    "source_id": result.get("source_id") or result.get("id"),
                    "facility_id": result.get("facility_id") or item.get("facility_id"),
                }
            )
            print(f"ok: {label}", file=sys.stderr)
        except (AgentApiError, ValueError, FileNotFoundError) as e:
            failed += 1
            results.append({"index": index, "label": label, "ok": False, "error": str(e)})
            print(f"fail: {label}: {e}", file=sys.stderr)
            if args.stop_on_error:
                break
    out = {"failed": failed, "results": results}
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if failed else 0


def _cmd_analyze_batch(args: argparse.Namespace) -> int:
    root = Path(args.images_dir)
    if not root.is_dir():
        print(f"ディレクトリがありません: {root}", file=sys.stderr)
        return 1
    paths = sorted(
        p for p in root.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_SUFFIXES
    )
    if not paths:
        print("対象画像がありません", file=sys.stderr)
        return 1
    out_dir = args.out_dir
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    client = AgentApiClient()
    results: list[dict] = []
    last_start: float | None = None
    failed = 0
    for path in paths:
        last_start = pace(last_start, args.min_interval_seconds)
        try:
            analyzed = client.analyze_image(path)
            entry: dict = {"ok": True, "path": str(path), "result": analyzed}
            if out_dir:
                out_path = out_dir / f"{path.stem}.json"
                out_path.write_text(
                    json.dumps(analyzed, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                entry["out"] = str(out_path)
        except (AgentApiError, ValueError, FileNotFoundError) as e:
            failed += 1
            entry = {"ok": False, "path": str(path), "error": str(e)}
            if args.stop_on_error:
                results.append(entry)
                break
        results.append(entry)
        print(f"{'ok' if entry['ok'] else 'fail'}: {path.name}", file=sys.stderr)
    print(json.dumps({"failed": failed, "results": results}, ensure_ascii=False, indent=2))
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="ynosis-agent",
        description="Ynosis Agent API CLI（施設・成分表の登録）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_csv = sub.add_parser("facilities", help="施設登録")
    p_csv_sub = p_csv.add_subparsers(dest="facilities_cmd", required=True)
    p_csv_file = p_csv_sub.add_parser("csv", help="調査 CSV を一括登録")
    p_csv_file.add_argument("csv_path", type=Path)
    p_csv_file.add_argument("--dry-run", action="store_true")
    p_csv_file.add_argument("--stop-on-error", action="store_true")
    p_csv_file.set_defaults(func=_cmd_facilities_csv)

    p_fac = sub.add_parser("facility", help="施設 JSON 1件")
    p_fac.add_argument("json_path", type=Path)
    p_fac.set_defaults(func=_cmd_facility_json)

    p_reg = sub.add_parser("register", help="成分表 + 施設を登録")
    p_reg.add_argument("json_path", type=Path)
    p_reg.add_argument(
        "--image",
        type=Path,
        default=None,
        help="成分表画像（新規源泉では必須。サーバーが圧縮保存）",
    )
    p_reg.set_defaults(func=_cmd_register)

    p_pp = sub.add_parser(
        "parse-prompt",
        help="書き起こし全文から本番抽出プロンプト（system/user）を取得",
    )
    p_pp.add_argument("text_path", type=Path)
    p_pp.add_argument("--out", type=Path, default=None)
    p_pp.set_defaults(func=_cmd_parse_prompt)

    p_parse = sub.add_parser(
        "parse",
        help="書き起こし全文を parsed にする（DI なし。--llm-json で手元抽出）",
    )
    p_parse.add_argument("text_path", type=Path)
    p_parse.add_argument(
        "--llm-json",
        type=Path,
        default=None,
        help="手元 LLM の抽出 JSON。省略時はサーバーが抽出",
    )
    p_parse.add_argument("--out", type=Path, default=None)
    p_parse.add_argument(
        "--for-register",
        action="store_true",
        help="parsed を prepare_parsed_for_save して出力",
    )
    p_parse.set_defaults(func=_cmd_parse)

    p_an = sub.add_parser("analyze", help="成分表画像を Ynosis OCR で解析（DB 未書込）")
    p_an.add_argument("image_path", type=Path)
    p_an.add_argument("--out", type=Path, help="結果 JSON の出力先")
    p_an.set_defaults(func=_cmd_analyze)

    p_anb = sub.add_parser("analyze-batch", help="ディレクトリ内の画像を逐次 OCR")
    p_anb.add_argument("images_dir", type=Path)
    p_anb.add_argument("--out-dir", type=Path, default=None)
    p_anb.add_argument(
        "--min-interval-seconds",
        type=float,
        default=DEFAULT_OCR_MIN_INTERVAL_SECONDS,
    )
    p_anb.add_argument("--stop-on-error", action="store_true")
    p_anb.set_defaults(func=_cmd_analyze_batch)

    p_rfi = sub.add_parser("register-from-image", help="Ynosis OCR → register")
    p_rfi.add_argument("image_path", type=Path)
    p_rfi.add_argument("--name", required=True)
    p_rfi.add_argument("--prefecture", required=True)
    p_rfi.add_argument("--facility-id", type=int, default=None)
    p_rfi.add_argument("--extra-json", type=Path, default=None)
    p_rfi.add_argument(
        "--min-interval-seconds",
        type=float,
        default=DEFAULT_REGISTER_MIN_INTERVAL_SECONDS,
        help="analyze と register の間隔（既定 20 秒・本番 512MB 対策）",
    )
    p_rfi.add_argument("--dry-run", action="store_true")
    p_rfi.set_defaults(func=_cmd_register_from_image)

    p_rft = sub.add_parser(
        "register-from-transcript",
        help="書き起こし txt → parse → register（Vision 推奨。--llm-json でサーバー LLM 省略可）",
    )
    p_rft.add_argument("text_path", type=Path)
    p_rft.add_argument("--image", type=Path, default=None, dest="image_path")
    p_rft.add_argument("--name", required=True)
    p_rft.add_argument("--prefecture", required=True)
    p_rft.add_argument("--facility-id", type=int, default=None)
    p_rft.add_argument("--source-id", type=int, default=None)
    p_rft.add_argument("--llm-json", type=Path, default=None)
    p_rft.add_argument("--extra-json", type=Path, default=None)
    p_rft.add_argument(
        "--min-interval-seconds",
        type=float,
        default=DEFAULT_REGISTER_MIN_INTERVAL_SECONDS,
    )
    p_rft.add_argument("--dry-run", action="store_true")
    p_rft.set_defaults(func=_cmd_register_from_transcript)

    p_rb = sub.add_parser(
        "register-batch",
        help="manifest JSON から成分表を逐次登録（3 件ごと 60 秒休憩が既定）",
    )
    p_rb.add_argument("manifest_path", type=Path)
    p_rb.add_argument("--out", type=Path, default=None)
    p_rb.add_argument(
        "--min-interval-seconds",
        type=float,
        default=DEFAULT_REGISTER_MIN_INTERVAL_SECONDS,
    )
    p_rb.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_BATCH_CHUNK_SIZE,
        help="この件数ごとに chunk-cooldown",
    )
    p_rb.add_argument(
        "--chunk-cooldown-seconds",
        type=float,
        default=DEFAULT_BATCH_CHUNK_COOLDOWN_SECONDS,
    )
    p_rb.add_argument("--stop-on-error", action="store_true")
    p_rb.set_defaults(func=_cmd_register_batch)

    p_search = sub.add_parser("search", help="施設検索")
    p_search.add_argument("--q", default=None)
    p_search.add_argument("--prefecture", default=None)
    p_search.add_argument("--area", default=None)
    p_search.add_argument("--onsen-name", default=None, dest="onsen_name")
    p_search.add_argument("--spring-type", default=None, dest="spring_type")
    p_search.add_argument("--tags", default=None)
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--skip", type=int, default=0)
    p_search.add_argument("--sort", default="default")
    p_search.set_defaults(func=_cmd_search)

    p_get = sub.add_parser("facility-get", help="施設詳細")
    p_get.add_argument("facility_id", type=int)
    p_get.set_defaults(func=_cmd_facility_get)

    args = parser.parse_args(argv)
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
