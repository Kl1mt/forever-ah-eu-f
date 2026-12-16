-- 0010: the skill a recipe needs, from the recipe item that teaches it (spec 08 section 2b).
--
-- Blizzard's item document says "Requires Tailoring (230)" as
-- preview_item.requirements.skill {profession.id, level} (fixture item_14526.json).
-- Recipes taught by a trainer have no item, so their skill stays unknown (NULL).

ALTER TABLE item
    ADD COLUMN skill_profession_id INT,
    ADD COLUMN skill_level         SMALLINT;

UPDATE item SET
    skill_profession_id = (raw->'preview_item'->'requirements'->'skill'->'profession'->>'id')::int,
    skill_level         = (raw->'preview_item'->'requirements'->'skill'->>'level')::smallint
WHERE source = 'blizzard'
  AND jsonb_typeof(raw->'preview_item'->'requirements'->'skill'->'level') = 'number'
  AND jsonb_typeof(raw->'preview_item'->'requirements'->'skill'->'profession'->'id') = 'number';

CREATE INDEX item_recipe_skill ON item (skill_profession_id) WHERE skill_profession_id IS NOT NULL;

-- A recipe item is a class-9 item named `<Prefix>: <recipe name>` that requires the
-- recipe's profession. Several items can teach one recipe; the lowest skill counts.
CREATE VIEW recipe_skill AS
SELECT r.recipe_id, min(i.skill_level)::int AS required_skill
FROM recipe r
JOIN item i
  ON i.skill_profession_id = r.profession_id
 AND i.class_id = 9
 AND strpos(i.name, ': ') > 0
 AND substr(i.name, strpos(i.name, ': ') + 2) = r.name
GROUP BY r.recipe_id;
