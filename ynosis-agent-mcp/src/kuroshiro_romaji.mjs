/** pykakasi hepburn と同等の romaji 化（kuroshiro + kuromoji）。 */

let kuroshiroPromise = null;

async function getKuroshiro() {
  if (!kuroshiroPromise) {
    kuroshiroPromise = (async () => {
      const KuroshiroModule = await import("kuroshiro");
      const KuromojiAnalyzerModule = await import("kuroshiro-analyzer-kuromoji");
      const Kuroshiro =
        KuroshiroModule.default?.default || KuroshiroModule.default || KuroshiroModule;
      const KuromojiAnalyzer = KuromojiAnalyzerModule.default || KuromojiAnalyzerModule;
      const instance = new Kuroshiro();
      await instance.init(new KuromojiAnalyzer());
      return instance;
    })();
  }
  return kuroshiroPromise;
}

export async function toRomajiHepburn(text) {
  const k = await getKuroshiro();
  const romaji = await k.convert(text, {
    to: "romaji",
    mode: "normal",
    romajiSystem: "hepburn",
  });
  return romaji.replace(/\s+/g, "").toLowerCase();
}
