End-to-end tests of session S8: the report screen, the report search, and coverage. Import
`test` and `expect` from `../support/app`.

They run on the real server with the fixture data. The server takes 10 questions a minute for each
user, so the tests that send turns use the accounts `p01` and `p02`. Of the other tests, only
those of `e2e/chat` use these accounts: its README has the count for each user.
