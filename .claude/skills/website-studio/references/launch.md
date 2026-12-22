# Preview and launch

`main` is the live site and `preview` is the version being reviewed. Host menus change, so check the host's current documentation if a step does not match.

## Before anything goes out
- The first preview must not be findable: add a `noindex` header for the preview address, and do not submit it to Google. Make sure that header does not reach the live domain.
- Do not connect the client's domain until approval.

## Netlify (default)
- Connect the private repo. Production branch `main`, build `node build.js`, publish `dist`.
- Turn on branch deploys for `preview`. The link looks like `https://preview--<site>.netlify.app`.
- Netlify Forms must be switched on. Check that every form is listed after the deploy, set the notification email, then send one marked test.
- Domain: add it in Netlify, then use the DNS values Netlify shows.

## Cloudflare Pages
- Same build settings. Branches get their own preview link. `_redirects` and `_headers` files work, but `netlify.toml` does not, so move its headers across.
- Netlify Forms do not work here. Forms need a Pages Function or a form service, spam protection, and a new line in the privacy policy.

## Vercel
- Same build settings, output folder `dist`. Branches get their own preview link.
- `_redirects`, `_headers` and `netlify.toml` do not work. Move them to `vercel.json`. Forms need a function or a form service.
- Check the current plan terms: the free plan has been limited to non-commercial use.

## Changing the domain
1. Save the current records to `docs/dns-before.md` first: A, CNAME, MX, TXT and nameservers.
2. Change only the web records. Leave MX and TXT exactly as they are, since they run the client's email. Changing nameservers moves everything, so avoid it.
3. Afterwards: both bare and `www` addresses work with HTTPS, every old link still works, email records match the saved copy, and a real test email arrives.

## If something breaks
Go back to the previous deploy in the host's dashboard, tell the owner what happened, and fix it on `preview`.
