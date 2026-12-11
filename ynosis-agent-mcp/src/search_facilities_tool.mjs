/** MCP search_facilities の説明（Python ynosis_agent.search_facilities_tool と同期）。 */

import { FACILITY_CERTIFICATION_OPTIONS } from "./certifications.mjs";
import { FACILITY_TAG_OPTIONS } from "./client.mjs";

export function searchFacilitiesToolDescription() {
  return (
    "施設を検索する（未承認の Agent 登録も含む）。" +
    "GET /api/facilities と同一のクエリ。複数値はカンマ区切り文字列。" +
    "到達圏: origin_prefecture（都道府県庁基準）または origin_lat+origin_lng、" +
    "max_travel_hours（目安 km = 時間×50）または max_distance_km、sort=distance 推奨。" +
    "組み合わせ例: missing=coords,address + result=aggregate&aggregate_by=missing で欠損項目別件数（limit で集計対象を cap）。" +
    "県別欠損: prefecture=○○県 + 同上。重複確認は find_existing_facility_candidates。" +
    "ローマ字 q（例: kusatsu）も施設名検索に使える。" +
    `tags（tags_match=all|any）: ${FACILITY_TAG_OPTIONS.join("、")}。` +
    `certifications（certifications_match=all|any）: ${FACILITY_CERTIFICATION_OPTIONS.join("、")}。` +
    "検索別名: 山形温泉道→やまがた温泉道。" +
    "一覧確認: get_tag_options / get_certification_options / get_facilities_search_options。" +
    "各施設の has_facility_photo が代表写真の有無（手動アップロードまたは Google 写真）。" +
    "fields=compact にも含まれる。内訳は has_uploaded_photo と has_google_photo_ref。" +
    "missing=photo は両方無い施設。missing=uploaded_photo は手動代表写真が無い施設" +
    "（Google 写真だけでも対象）。"
  );
}
