from pipeline import QwenPageGenerator
import json


def main():
    # read json file
    with open("prompt.json", "r") as f:
        prompts = json.load(f)
    for x in range(len(prompts)):
        x = 5
        generator = QwenPageGenerator(model="gemma2:2b-instruct-q4_K_M", temperature=0.2)



        user_prompt = prompts[x]["html"] + prompts[x]["style"] + prompts[x]["js"]
        web_name = prompts[x]["website_name"]
        output_path = "output/" + web_name + ".html"

        print(f"\n[Step 0 - User Prompt] -> {user_prompt}")

        html_result, stats = generator.generate_page(
            user_prompt=user_prompt,
            title=web_name,
            output_path=output_path,
        )

        print(
            f"\nBuilt output/{web_name}.html in {stats['elapsed_sec']}s "
            f"({stats['output_tokens']} tokens)"
        )
        break


if __name__ == "__main__":
    main()