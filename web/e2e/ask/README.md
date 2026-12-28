End-to-end tests of session S7: the shell, sign-in, and the ask screen. Import `test` and
`expect` from `../support/app`. The ask screen is `#/chat`: the classic view, with `#/ask`, is
switched off.

The tests run on the real server and the fakes, signed in through `/dev/login` (`openAs`). The
server takes 10 questions a minute for each user, so `ask.spec.ts` asks as p03
("Back from a report" as p04, and one question of the brief as p01, whose "my names" are the
companies of Analyst A) and `end-to-end.spec.ts` as p04; `e2e/reports` has p01 and p02.
`e2e/chat` asks as p01, p02 and p04 too: its README has the count for each user. The tests of the
password form create their own account with the account tool. Canned replies are in
`fixtures/models/`.
