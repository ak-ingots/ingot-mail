A text that is not a single address, `"al@b.c, eve@b.c"`, and a header of the
content, `Content-Language` for one, are refused by `MailHeaderError`, by any
mailer: the first raised a bare `ValueError` in `AiosmtplibMailer`, the second was
dropped in silence. `MailerContract` tells both.
