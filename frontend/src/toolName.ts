export function toolName(name: string) {
  switch (name) {
    case "get_assessment_pack": return "Получение критериев и эталона";
    case "count_answer_words": return "Подсчёт слов";
    case "inspect_answer_table": return "Проверка таблицы";
    default: return "Неизвестный инструмент";
  }
}
