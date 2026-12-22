import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import i18next from 'eslint-plugin-i18next'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  {
    ignores: ['dist', 'dist-media', 'playwright-report', 'test-results', 'src/lib/api/schema.d.ts'],
  },
  js.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      '@typescript-eslint/no-explicit-any': 'error',
    },
  },
  {
    // Words a person reads belong in src/locales, so that the Tamil version is never missing one.
    files: ['src/**/*.tsx'],
    ignores: ['src/**/*.test.tsx'],
    ...i18next.configs['flat/recommended'],
    rules: {
      'i18next/no-literal-string': [
        'error',
        // The product's name is the same in every language.
        {
          // Text, and the attributes people hear or see. `jsx-text-only` let an English
          // `aria-label` through.
          mode: 'jsx-only',
          'jsx-attributes': {
            include: [
              'aria-label',
              'aria-valuetext',
              'title',
              'placeholder',
              'alt',
              'label',
              'message',
            ],
          },
          // `form.register('name')` names a field; it is not something anyone reads.
          callees: {
            exclude: [
              'i18n(ext)?',
              't',
              'form\\.register',
              'require',
              'includes',
              'startsWith',
              'useState',
            ],
          },
          words: {
            exclude: [
              '^[\\s←·]*ReliefGrid[\\s←·]*$',
              // Punctuation and numbers alone say nothing in any language.
              '^[\\s\\d.,:;·•—–()“”"\'←→/|…%+-]*$',
              // A translation key, such as `admin.when`.
              '^[a-z][A-Za-z_]*(\\.[A-Za-z0-9_-]+)+$',
            ],
          },
        },
      ],
    },
  },
  { files: ['scripts/**/*.mjs'], languageOptions: { globals: globals.node } },
  { files: ['tests/**'], rules: { '@typescript-eslint/no-non-null-assertion': 'off' } },
)
