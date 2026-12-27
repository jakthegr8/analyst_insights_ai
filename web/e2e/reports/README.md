End-to-end tests of session S8: the report screen, the report search, and coverage. Import
`test` and `expect` from `../support/app`.

They run on the real server with the fixture data. The server takes 10 questions a minute for each
user, so the tests that send turns use the accounts `p01` and `p02`. Of the other tests, those of
`e2e/chat` ask as both, and one of `e2e/ask` asks as p01: the README of `e2e/chat` has the count
for each user. The tests of `asked.spec.ts` make an account each: a report shows the earlier
questions of its user, so a question of another test would show there too.
