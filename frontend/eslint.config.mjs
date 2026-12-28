import ts from './quality/node_modules/typescript-eslint/dist/index.js'
export default [{
  files:['src/**/*.ts','src/**/*.tsx','e2e/**/*.ts'],
  languageOptions:{parser:ts.parser},
  rules:{'no-debugger':'error','no-dupe-keys':'error','no-duplicate-case':'error','no-unreachable':'error','no-unsafe-finally':'error','no-fallthrough':'error','no-constant-binary-expression':'error','no-async-promise-executor':'error','no-eval':'error'}
}]
