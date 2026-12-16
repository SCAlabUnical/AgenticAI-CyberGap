// Select the completed answer, never intermediate assistant commentary.
export function parseChoice(b, allowed) {
  if (b.status !== 'completed') throw Error('Invalid/incomplete model output');
  const messages = b.output.filter(x => x.type === 'message' && x.role === 'assistant');
  const final = messages.filter(x => x.phase === 'final_answer');
  const selected = final.length ? final : messages.filter(x => x.phase == null);
  if (selected.length !== 1) throw Error('Missing or ambiguous final answer');
  const content = selected[0].content.filter(x => x.type === 'output_text').map(x => x.text).join('');
  const c = JSON.parse(content);
  if (!allowed.includes(c.action)) throw Error('Illegal model choice');
  return c;
}
