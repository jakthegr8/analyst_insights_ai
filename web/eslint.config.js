// @ts-check
const eslint = require('@eslint/js');
const tseslint = require('typescript-eslint');
const angular = require('angular-eslint');

// Text from the server is shown with interpolation only (docs/specs/09-web-ui.md).
const NO_MARKUP_BINDING = {
  selector: 'BoundAttribute[name=/^(inner|outer)HTML$/]',
  message: 'Do not bind innerHTML. Show text from the server with interpolation.',
};
const NO_SANITISER_BYPASS = [
  {
    selector: 'Identifier[name=/^bypassSecurityTrust/]',
    message: 'Do not bypass the sanitiser.',
  },
  {
    selector: 'Literal[value=/^bypassSecurityTrust/]',
    message: 'Do not bypass the sanitiser.',
  },
];

module.exports = tseslint.config(
  {
    ignores: [
      'dist/',
      'coverage/',
      '.angular/',
      'playwright-report/',
      'test-results/',
      'src/app/core/api.schema.ts',
    ],
  },
  {
    files: ['**/*.ts'],
    extends: [
      eslint.configs.recommended,
      ...tseslint.configs.recommended,
      ...tseslint.configs.stylistic,
      ...angular.configs.tsRecommended,
    ],
    processor: angular.processInlineTemplates,
    rules: {
      // The application is built from NgModules: every component has `standalone: false`.
      '@angular-eslint/prefer-standalone': 'off',
      '@angular-eslint/directive-selector': [
        'error',
        { type: 'attribute', prefix: 'aia', style: 'camelCase' },
      ],
      '@angular-eslint/component-selector': [
        'error',
        { type: 'element', prefix: 'aia', style: 'kebab-case' },
      ],
      'no-restricted-syntax': ['error', ...NO_SANITISER_BYPASS],
    },
  },
  {
    files: ['**/*.html'],
    extends: [...angular.configs.templateRecommended, ...angular.configs.templateAccessibility],
    rules: {
      'no-restricted-syntax': ['error', NO_MARKUP_BINDING],
    },
  },
);
