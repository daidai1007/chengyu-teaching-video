# 输入格式

将用户输入整理为 UTF-8 JSON：

```json
{
  "items": [
    {
      "idiom": "层出不穷",
      "pinyin": "céng chū bù qióng",
      "sentiment": "中性",
      "meaning": "事物接连出现（侧重连续不断）"
    },
    {
      "idiom": "此消彼长",
      "pinyin": "cǐ xiāo bǐ zhǎng",
      "sentiment": "中性",
      "meaning": "一方减弱的同时另一方增强（侧重此长彼消）"
    },
    {
      "idiom": "此起彼伏",
      "pinyin": "cǐ qǐ bǐ fú",
      "sentiment": "中性",
      "meaning": "这里起来，那里落下，事物连续交替出现（侧重连续交替）"
    }
  ],
  "course_id": "CY-示例",
  "category": "成语",
  "output_stem": "成语教学_层出不穷_此消彼长_此起彼伏"
}
```

要求：

- `items` 必须包含两至四个对象，并按视频中从上到下的顺序保存。
- `idiom`、`pinyin`、`sentiment`和`meaning`必须为非空字符串。
- `pinyin`必须小写、带声调符号，音节之间空一格；不要包含括号。
- `sentiment`只能是`中性`、`褒义`或`贬义`。
- `questions` 仅在明确要求时提供，例如 `[{"text":"原题","answer":"答案"}]`。
- `text` 必须保存用户原文；不要自动替换标点或措辞。
- `answer` 可为空；能够唯一判断时补充，否则保留为空。
- `output_stem` 可省略，脚本会依据所有词项生成安全文件名。每次用新输出目录。
- 可在 item 中另存经核对的 display_meaning，作为版式精简稿；原 meaning 永远保留。course_id 用真实唯一编号；category 用成语、实词或类比词。
- 正式合成时，工作副本需有 `review` 对象，`course_id` 与本组一致，`background_story_approved` 为布尔 true，`evidence` 引用本轮实际用户确认。未通过或版本变化时不能沿用。此字段是记录，不代替确认。
- 发布文案题头为【课程ID】成语辨析，别再傻傻分不清了！（按类别更换“成语”）。空行分段，按视频顺序逐词写“词项：释义，侧重‘差异’。”（实际使用中文双引号）、🌷用法总结：每行“具体情境”——用词项、🏵️带背口诀：每行词项——词项加记忆短句。末行 #考公 #事业编 #言语理解 #逻辑填空。避免重复侧重、填空、选项和答案。
