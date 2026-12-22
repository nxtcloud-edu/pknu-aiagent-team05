// 점검 스크립트가 만든 닉네임(shot1234, tr1234)과 점수만 삭제
import { DatabaseSync } from 'node:sqlite';
const db = new DatabaseSync(new URL('../db/data/game.db', import.meta.url).pathname.replace(/^\/(\w:)/, '$1'));
const ids = db.prepare("SELECT id FROM players WHERE nickname GLOB 'shot[0-9]*' OR nickname GLOB 'tr[0-9]*'").all().map((r) => r.id);
for (const id of ids) {
  db.prepare('DELETE FROM scores WHERE player_id = ?').run(id);
  db.prepare('DELETE FROM players WHERE id = ?').run(id);
}
console.log('삭제', ids.length, '명 / 남은 닉네임:', db.prepare('SELECT nickname FROM players').all().map((r) => r.nickname).join(', '));
