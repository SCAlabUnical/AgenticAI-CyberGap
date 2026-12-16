export const model = 'gpt-6-luna',
  efforts = ['low', 'medium', 'xhigh'];
export function settings(req, effort) {
  return {
    ...req,
    model,
    max_output_tokens: 8192,
    reasoning: {
      effort
    }
  };
}
