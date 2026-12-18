import tseslint from "typescript-eslint";
import prettier from "eslint-config-prettier";
import perfectionist from "eslint-plugin-perfectionist";
import unusedImports from "eslint-plugin-unused-imports";
import { configs, plugins } from "eslint-config-airbnb-extended";

const LINE_LENGTH_ORDER = { order: "asc", type: "line-length" };

export default tseslint.config(
    { ignores: ["dist", "node_modules", "src-tauri"] },
    plugins.stylistic,
    plugins.importX,
    plugins.react,
    plugins.reactA11y,
    plugins.reactHooks,
    plugins.typescriptEslint,
    ...configs.react.recommended,
    ...configs.react.typescript,
    {
        languageOptions: {
            parserOptions: { projectService: { allowDefaultProject: ["eslint.config.js"] } },
        },
        plugins: { perfectionist, "unused-imports": unusedImports },
        rules: {
            "@typescript-eslint/no-unused-vars": [
                "warn",
                { args: "none", varsIgnorePattern: "^_" },
            ],
            // perfectionist decides import order; Preact components need no React in scope
            "import-x/order": "off",
            "import-x/prefer-default-export": "off",
            "perfectionist/sort-exports": ["warn", LINE_LENGTH_ORDER],
            "perfectionist/sort-imports": [
                "warn",
                {
                    ...LINE_LENGTH_ORDER,
                    groups: [["builtin", "external"], "type", ["parent", "sibling", "index"]],
                    newlinesBetween: 1,
                },
            ],
            "perfectionist/sort-named-exports": ["warn", LINE_LENGTH_ORDER],
            "perfectionist/sort-named-imports": ["warn", LINE_LENGTH_ORDER],
            "react/react-in-jsx-scope": "off",
            "react/require-default-props": "off",
            "unused-imports/no-unused-imports": "warn",
        },
        settings: { react: { version: "18.3" } },
    },
    prettier
);
