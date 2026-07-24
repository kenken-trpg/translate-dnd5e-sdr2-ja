/**
 * Babele registration for this translation module.
 * - Registers for both "ja" and "ja-JP" style language codes.
 */
Hooks.on("init", () => {
  const babele = game?.babele;
  if (!babele) return;

  const current = game.i18n?.lang ?? "ja";
  const base = current.split("-")[0];
  const langs = Array.from(new Set([current, base]));

  for (const lang of langs) {
    try {
      babele.register({
          module: "translate-dnd5e-sdr2-ja",
          lang,
          dir: "compendium",
          compendium: {
              "dnd5e.content24": {
                  label: "ルール",
                  path: "dnd5e.content24.json",
                  converter: "journalEntryFullById"
              },
              "dnd5e.origins24": {
                  label: "出自",
                  path: "dnd5e.origins24.json"
              },
              "dnd5e.classes24": {
                  label: "クラス",
                  path: "dnd5e.classes24.json"
              },
              "dnd5e.feats24": {
                  label: "特技",
                  path: "dnd5e.feats24.json"
              },
              "dnd5e.spells24": {
                  label: "呪文",
                  path: "dnd5e.spells24.json"
              },
              "dnd5e.equipment24": {
                  label: "装備",
                  path: "dnd5e.equipment24.json"
              },
              "dnd5e.tables24": {
                  label: "表",
                  path: "dnd5e.tables24.json"
              },
              "dnd5e.monsterfeatures24": {
                  label: "モンスターの特徴",
                  path: "dnd5e.monsterfeatures24.json"
              },
              "dnd5e.actors24": {
                  label: "アクター",
                  path: "dnd5e.actors24.json",
                  converter: "actorFullById"
              }
          }
      });
        console.log(`[Babele - translate-dnd5e-sdr2-ja] Registered for lang="${lang}" (dir=compendium)`);
    } catch (err) {
        console.error(`[Babele - translate-dnd5e-sdr2-ja] Failed registering for lang="${lang}"`, err);
    }
  }
});
