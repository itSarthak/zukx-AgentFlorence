// Every number visible on screen must be in the approved plan. The worker computes the allowed set
// with the same rules (core/numbers.py).
const UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
const TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
const SCALES = { hundred: 100, thousand: 1000, million: 1000000, billion: 1000000000 };

const wordValue = (w) => (UNITS.includes(w) ? UNITS.indexOf(w) : (TENS[w] ?? null));
const format = (n) => String(Number(n.toFixed(6)));

export function numbersIn(text) {
  const tokens = text.toLowerCase().match(/\d[\d,]*(?:\.\d+)?|[a-z]+/g) ?? [];
  const found = [];
  for (let i = 0; i < tokens.length; ) {
    if (/^\d/.test(tokens[i])) {
      found.push(format(Number(tokens[i].replaceAll(",", ""))));
      i++;
      continue;
    }
    if (wordValue(tokens[i]) === null && !(tokens[i] in SCALES)) {
      i++;
      continue;
    }
    let total = 0;
    let current = 0;
    let words = 0;
    const first = tokens[i];
    for (; i < tokens.length; i++) {
      const word = tokens[i];
      const value = wordValue(word);
      if (value !== null) current += value;
      else if (word === "hundred") current = (current || 1) * 100;
      else if (word in SCALES) {
        total += (current || 1) * SCALES[word];
        current = 0;
      } else if (word === "and" && words && i + 1 < tokens.length && wordValue(tokens[i + 1]) !== null) continue;
      else break;
      words++;
    }
    let result = total + current;
    if (tokens[i] === "point" && wordValue(tokens[i + 1] ?? "") !== null) {
      let digits = "";
      for (i++; i < tokens.length && wordValue(tokens[i]) !== null && wordValue(tokens[i]) < 10; i++) digits += wordValue(tokens[i]);
      result += Number(`0.${digits}`);
      words++;
    }
    // "one idea" counts nothing; "one" on its own is read as a determiner.
    if (!(words === 1 && first === "one")) found.push(format(result));
  }
  return found;
}

export function numberProblems({ texts }, allowed) {
  const set = new Set(allowed);
  return texts.flatMap((t) =>
    numbersIn(t.text)
      .filter((n) => !set.has(n))
      .map((n) => ({ message: `the number ${n} on screen ("${t.text.trim().slice(0, 40)}") is not in the approved plan` })),
  );
}
