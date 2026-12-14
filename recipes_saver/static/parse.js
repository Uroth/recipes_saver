document.getElementById('parse').addEventListener('click', () => {
  // Facebook often drops line breaks, so put headings and bullets on their own lines
  const text = document.getElementById('desc').value
    .replace(/(ingredien(?:ts|ser)[^:\n]{0,20}:)/gi, '\n$1\n')
    .replace(/(instructions|method|directions|steps|how to make[^:\n]{0,20}|gör så här|instruktioner|macros|nutrition)\s*:/gi, '\n$1:\n')
    .replace(/[•▪●◦✅]/g, '\n');
  const lines = text.split('\n').map(l => l.trim());
  // Splits "(80g)1/2 cup", "eggs1 banana" and "saltCinnamon" into separate items
  const unglue = l => l.split(/(?<=[\p{L})\].!:])(?=[\d½¼¾⅓⅔])|(?<=[\p{Ll})])(?=\p{Lu}\p{Ll})/u).map(x => x.trim());
  const clean = l => l.replace(/^[^\p{L}\p{N}½¼¾⅓⅔]+/u, '');
  const head = l => l.length < 60 && /ingredien(t|s)|what you.?ll need|you.?ll need/i.test(l);
  const stop = /^(instructions?|method|directions?|steps|how to|preparation|gör så här|instruktioner|tillagning|macros|nutrition|follow)(?!\p{L})/iu;
  const start = lines.findIndex(head);
  let found = [];
  if (start >= 0) {
    for (const raw of lines.slice(start + 1).flatMap(unglue)) {
      if (stop.test(clean(raw))) break;
      if (raw && !raw.startsWith('#') && !head(raw)) found.push(clean(raw));
    }
  } else {
    found = lines.map(clean).filter(l => /^[\d½¼¾⅓⅔]/.test(l) && !/^\d+[.)]\s/.test(l));
  }
  found = found.filter(Boolean);
  const box = document.querySelector('textarea[name=ingredients]');
  if (found.length) box.value = [box.value.trim(), ...found].filter(Boolean).join('\n');
  document.getElementById('parsed').textContent = found.length
    ? `Added ${found.length} lines. Check them below.` : 'No ingredients found.';
});
