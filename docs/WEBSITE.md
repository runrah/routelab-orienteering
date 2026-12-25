# The website

`npm run build` writes the website to `dist/site/`. It is a static site: no server, no accounts and no cost for hosting. Maps and courses stay in the user's browser and are never uploaded.

`npm run generator` adds the part that makes maps from laser data (`dist/site/gen/`, about 120 MB, loaded only when someone uses it).

`.github/workflows/website.yml` builds it after every change to `main` and puts it on GitHub Pages. It does nothing while the repository is private.

## Going online

1. Check that no map, course or private detail is in the repository or its history. Both become public.
2. **Settings > General**, at the bottom: **Change visibility > Change to public**.
3. **Settings > Pages > Build and deployment > Source**: choose **GitHub Actions**.
4. **Actions > Website > Run workflow**. After a minute or two the site is at `https://<user>.github.io/<repository>/`.

## Your own domain

The order matters: with the DNS records in place before GitHub knows the domain, somebody else could use the address for their own site.

1. Prove that the domain is yours: **Settings of your account > Pages > Add a domain**. Add the TXT record it shows where the domain was bought, then press **Verify**. Leave the record there.
2. Go online as above.
3. In the repository: **Settings > Pages > Custom domain**: type the domain and save.
4. Where the domain was bought, remove the parking or forwarding records it came with, and add these. Never add a `*` record.

   | Type | Name | Value |
   |---|---|---|
   | A | `@` | `185.199.108.153` |
   | A | `@` | `185.199.109.153` |
   | A | `@` | `185.199.110.153` |
   | A | `@` | `185.199.111.153` |
   | CNAME | `www` | `<user>.github.io` |

   Check them against [GitHub's list](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site).
5. It can take up to a day. Then tick **Enforce HTTPS**.

A browser keeps saved work per web address. After a move to a new address, people have to bring their work along with **File > Versions and sharing > Save all versions (.zip)** and open that file at the new address.

## Your own copy

Fork the repository and follow the same steps. The link to the source on the start page then points to your fork. For another host, set `SOURCE_URL` when you build, and upload `dist/site/`.
