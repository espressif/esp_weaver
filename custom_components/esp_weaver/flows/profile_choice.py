# SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
#
# SPDX-License-Identifier: Apache-2.0

"""Choosing the product a node is bound to, shared by both flows."""

from abc import abstractmethod
from collections import Counter
from collections.abc import Iterable
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntryBaseFlow, ConfigFlowResult
from homeassistant.helpers import selector
import voluptuous as vol

from ..helpers.translations import async_common_message, async_common_messages
from ..profiles import (
    SOURCE_ORDER,
    SOURCE_REPO,
    CatalogError,
    ProductCandidate,
    ProductLine,
    ProfileCatalog,
    async_fetch_content,
    async_refresh_catalog,
    async_registry_for_candidate,
    async_sync_binding_issues,
    build_preview,
    misfit,
    reported_model,
    sdk_misfit,
    setup_report,
)
from .const import (
    ABORT_NODE_UNREAD,
    ABORT_SUMMARY_FAILED,
    ERROR_PROFILE_FETCH_FAILED,
    ERROR_PROFILE_UNKNOWN,
    ERROR_VENDOR_UNKNOWN,
    FIELD_PROFILE,
    FIELD_VENDOR,
    MESSAGE_MISMATCH_PREFIX,
    MESSAGE_REPOSITORY_FOLLOWING,
    MESSAGE_REPOSITORY_FOLLOWING_UNREAD,
    MESSAGE_REPOSITORY_OFFLINE,
    MESSAGE_SOURCE_PREFIX,
    MESSAGE_SOURCE_REPO_FOLLOWING,
    NOTHING,
    PLACEHOLDER_CURRENT,
    PLACEHOLDER_PRODUCT,
    PLACEHOLDER_PRODUCT_COUNT,
    PLACEHOLDER_REASON,
    PLACEHOLDER_REPORTED_MODEL,
    PLACEHOLDER_REPOSITORY,
    PLACEHOLDER_RESULT,
    PLACEHOLDER_VENDOR,
    PLACEHOLDER_VENDOR_COUNT,
    STEP_DEVICE_MISMATCH,
    STEP_PROFILE_VENDOR,
)
from .schemas import NAV_ACTION_FIELD

# What Markdown reads as markup inside a run of text; see markdown_literal.
_MARKDOWN_MARKS = str.maketrans({c: f"\\{c}" for c in "\\*_`[]<>~|"})


def markdown_literal(text: str) -> str:
    """Return ``text`` so that Markdown shows it as written.

    Step descriptions are rendered as Markdown, where a ``*`` in a model or
    title would be read as emphasis and a ``|`` in a table row as the end of
    its cell. Not for a step's title, which is shown as written.
    """
    return text.translate(_MARKDOWN_MARKS)


_LOGGER = logging.getLogger(__name__)


def _options_shown_as_labels(labels: list[str]) -> list[selector.SelectOptionDict]:
    """Return a dropdown whose options post back the text they show.

    A filterable list (``custom_value``) shows a picked option's value, not
    its label, so the label is the value too and the step maps it back.
    """
    return [selector.SelectOptionDict(label=label, value=label) for label in labels]


def _vendor_labels(vendors: Iterable[str], names: dict[str, str]) -> dict[str, str]:
    """Return the line of each vendor in the list, by vendor id.

    Vendors that share a name are told apart by their ids.
    """
    labels = {vendor: names.get(vendor, vendor) for vendor in vendors}
    repeated = {label for label, n in Counter(labels.values()).items() if n > 1}
    return {
        vendor: f"{label} ({vendor})" if label in repeated else label
        for vendor, label in labels.items()
    }


def _profile_labels(
    lines: list[ProductLine],
    source_names: dict[str, str],
    language: str,
) -> dict[str, str]:
    """Return how each line of a vendor's product list reads, by the line's key.

    A line is the product as the user reads it, "Lightbulb-A10", whatever SDKs
    it has a file for. A product held in more than one version has each line
    marked with where it is from ("[built-in]", "[repository]", "[your
    folder]", "[cached]"); lines that would still read the same also get the
    file name or the copy's hash.
    """
    places = Counter(line.head.id for line in lines)
    labels = {
        line.key: (
            f"{line.head.localized_name(language)}  "
            f"[{source_names.get(line.head.source, line.head.source)}]"
            if places[line.head.id] > 1
            else line.head.localized_name(language)
        )
        for line in lines
    }
    repeated = {label for label, n in Counter(labels.values()).items() if n > 1}
    for line in lines:
        if (label := labels[line.key]) not in repeated:
            continue
        detail = line.head.location or line.head.hash
        labels[line.key] = (
            f"{label[:-1]}: {detail}]"
            if label.endswith("]")
            else f"{label}  [{detail}]"
        )
    return labels


class ProfileChoiceMixin(ConfigEntryBaseFlow):
    """Choosing a product for a node, shared by the config and options flows.

    Only what happens on confirmation differs.
    """

    def _init_profile_choice(self) -> None:
        """Start with nothing chosen and nothing known about the node."""
        self._catalog: ProfileCatalog | None = None
        # The node's object model and current values, from whichever path
        # reached the node. Empty when it could not be read.
        self._node_config: dict[str, Any] = {}
        self._node_params: dict[str, Any] = {}
        self._node_id: str = ""
        # Whether the node's model is held against the product; the local path
        # clears it for a device whose mDNS record carried no model.
        self._identity_advertised: bool = True
        # The node's SDK, "classic" or "neo"; None until it is known.
        self._sdk: str | None = None
        # The line the user picked, and the edition of it the node is bound
        # to: the one for the node's SDK, the line's head until that is known.
        self._line: ProductLine | None = None
        self._chosen: ProductCandidate | None = None
        self._report: dict[str, Any] | None = None
        # The vendor picked in the first step; the second lists its products.
        self._vendor: str | None = None
        # What each form shows and posts back, mapped to what it stands for:
        # the vendor id, the candidate key. See _options_shown_as_labels.
        self._vendor_by_label: dict[str, str] = {}
        self._profile_by_label: dict[str, str] = {}

    async def _async_message(self, key: str, **placeholders: str) -> str:
        """Return one server-rendered fragment from the common catalogue."""
        return await async_common_message(self.hass, key, **placeholders)

    async def _async_source_names(self) -> dict[str, str]:
        """Return how each candidate source is named in the list.

        The repository is named by the pull request while one is followed,
        since that is what its author is looking for in the list.
        """
        assert self._catalog is not None
        keys = {f"{MESSAGE_SOURCE_PREFIX}{source}": source for source in SOURCE_ORDER}
        named = await async_common_messages(self.hass, *keys)
        names = {source: named[key] for key, source in keys.items()}
        if self._catalog.repository_source:
            names[SOURCE_REPO] = await self._async_message(
                MESSAGE_SOURCE_REPO_FOLLOWING, source=self._catalog.repository_source
            )
        return names

    def _product_title(self, candidate: ProductCandidate) -> str:
        """Return a product title in Home Assistant's configured language."""
        return candidate.localized_title(self.hass.config.language)

    async def _async_repository_notice(self) -> str:
        """Return what to say about the repository copy, or nothing.

        A line when the copy follows a pull request rather than the
        published index, and a line when it could not be refreshed.
        """
        assert self._catalog is not None
        catalog = self._catalog
        lines: list[str] = []
        if catalog.repository_source:
            if catalog.repository_commit:
                lines.append(
                    await self._async_message(
                        MESSAGE_REPOSITORY_FOLLOWING,
                        source=catalog.repository_source,
                        commit=catalog.repository_commit[:7],
                    )
                )
            else:
                lines.append(
                    await self._async_message(
                        MESSAGE_REPOSITORY_FOLLOWING_UNREAD,
                        source=catalog.repository_source,
                    )
                )
        if catalog.index_error:
            lines.append(await self._async_message(MESSAGE_REPOSITORY_OFFLINE))
        # The paragraph break belongs here, not in the string: translation
        # strings may not start or end with whitespace.
        return "".join(f"\n\n{line}" for line in lines)

    async def _async_show_vendor_select(
        self,
        step_id: str,
        *,
        errors: dict[str, str] | None = None,
        current: str | None = None,
        result: str = "",
        back: bool = False,
    ) -> ConfigFlowResult:
        """Show the vendors that have products, nothing preselected.

        The catalog is read afresh here, since the user may have just dropped a
        file in. The repository index is refreshed once per flow, the first
        time this form shows; coming back later rereads the disk only. A
        repository product's file is downloaded when it is picked.
        The bindings are checked against what was read, so a newer profile
        found on the way in raises its repair even if the flow is abandoned.

        Args:
            step_id: Which form to show; the options flow has its own.
            errors: What went wrong with the last choice, if anything.
            current: The product the device is bound to today.
            result: Confirmation of a file imported the step before.
            back: Whether there is a step before, to offer going back to.
        """
        self._catalog = await async_refresh_catalog(
            self.hass, online=self._catalog is None
        )
        async_sync_binding_issues(self.hass, self._catalog)
        self._vendor = None
        # Once the node's SDK is known (rebinding an entry), a vendor with no
        # product for it is left off, as its products are.
        vendors = self._catalog.vendors(self._sdk)
        vendor_names: dict[str, str] = {}
        for candidate in self._catalog.sorted():
            name = candidate.localized_vendor(self.hass.config.language)
            # A profile without display metadata must not overwrite the
            # localized name supplied by another product of the same vendor.
            if candidate.vendor not in vendor_names or name != candidate.vendor:
                vendor_names[candidate.vendor] = name

        # Just the names: a list of brands, as on a shelf.
        labels = _vendor_labels(vendors, vendor_names)
        self._vendor_by_label = {label: vendor for vendor, label in labels.items()}
        options = _options_shown_as_labels(list(labels.values()))
        repository = await self._async_repository_notice()
        # This step has no fixed sentence before the notice. An imported-file
        # confirmation already ends with its own paragraph break.
        if step_id == STEP_PROFILE_VENDOR:
            repository = repository.lstrip("\n")
        vendor_field = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=options,
                mode=selector.SelectSelectorMode.DROPDOWN,
                custom_value=True,
            )
        )

        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {vol.Optional(FIELD_VENDOR): vendor_field, **NAV_ACTION_FIELD}
                if back
                else {vol.Required(FIELD_VENDOR): vendor_field}
            ),
            errors=errors or {},
            description_placeholders={
                PLACEHOLDER_VENDOR_COUNT: str(len(vendors)),
                # Keep placeholders used by earlier translations so a
                # frontend translation cache cannot break during an upgrade.
                PLACEHOLDER_PRODUCT_COUNT: str(len(self._catalog.lines(sdk=self._sdk))),
                PLACEHOLDER_REPOSITORY: repository,
                PLACEHOLDER_CURRENT: markdown_literal(current or NOTHING),
                PLACEHOLDER_RESULT: result,
            },
        )

    async def _async_choose_vendor(self, vendor: str | None) -> str | None:
        """Take the vendor the user picked; return the form error, if any.

        The form posts the line shown; a vendor id is accepted as well.
        """
        # Read when the vendor form was shown, which is the only way here.
        assert self._catalog is not None
        vendor = self._vendor_by_label.get(vendor or "", vendor)
        if not vendor or vendor not in self._catalog.vendors(self._sdk):
            return ERROR_VENDOR_UNKNOWN
        self._vendor = vendor
        return None

    async def _async_show_profile_select(
        self,
        step_id: str,
        *,
        errors: dict[str, str] | None = None,
        current: str | None = None,
    ) -> ConfigFlowResult:
        """Show the chosen vendor's products, grouped by kind, nothing preselected.

        Args:
            step_id: Which form to show; the options flow has its own.
            errors: What went wrong with the last choice, if anything.
            current: The product the device is bound to today.
        """
        assert self._catalog is not None
        # Once the node's SDK is known (a rebind), products with no edition
        # for it are left off the list.
        lines = self._catalog.lines(self._vendor, self._sdk)
        vendor_name = (
            lines[0].head.localized_vendor(self.hass.config.language)
            if lines
            else self._vendor or NOTHING
        )
        labels = _profile_labels(
            lines,
            await self._async_source_names(),
            self.hass.config.language,
        )
        self._profile_by_label = {label: key for key, label in labels.items()}
        options = _options_shown_as_labels([labels[line.key] for line in lines])
        repository = await self._async_repository_notice()

        # The vendor list is always the step before, in both flows.
        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Optional(FIELD_PROFILE): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                            # custom_value makes the frontend render a
                            # filtering combo box; free text comes back as
                            # an unknown label and gets profile_unknown.
                            custom_value=True,
                        )
                    ),
                    **NAV_ACTION_FIELD,
                }
            ),
            errors=errors or {},
            description_placeholders={
                PLACEHOLDER_VENDOR: vendor_name,
                PLACEHOLDER_PRODUCT_COUNT: str(len(lines)),
                # Kept for compatibility with translations cached before the
                # repository notice was removed from this page.
                PLACEHOLDER_REPOSITORY: repository,
                PLACEHOLDER_CURRENT: markdown_literal(current or NOTHING),
            },
        )

    async def _async_choose_profile(self, candidate_key: str | None) -> str | None:
        """Take the user's choice and fetch its content; return any form error.

        The form posts the line shown; a candidate key is accepted as well.
        Every edition on the line is fetched, since the node's SDK may not be
        known yet.
        """
        assert self._catalog is not None
        candidate_key = self._profile_by_label.get(candidate_key or "", candidate_key)
        line = self._catalog.line_of(candidate_key or "")
        if line is None:
            return ERROR_PROFILE_UNKNOWN

        fetched: list[ProductCandidate] = []
        for edition in line.editions:
            try:
                fetched.append(await async_fetch_content(self.hass, edition))
            except CatalogError as err:
                _LOGGER.warning("Profile %s could not be fetched: %s", edition.id, err)
                return ERROR_PROFILE_FETCH_FAILED

        self._line = ProductLine(tuple(fetched))
        self._settle_edition()
        return None

    def _settle_edition(self) -> None:
        """Choose the edition of the picked line for the node's SDK.

        Called when the line is picked and whenever the node's SDK becomes
        known. The head stands until then, and where the line has no edition
        for the SDK, which ``_misfit`` refuses.
        """
        if self._line is None:
            return
        self._chosen = self._line.for_sdk(self._sdk) or self._line.head
        self._report = None

    async def _async_rehearse(self) -> None:
        """Work out what the chosen product would build for the node, if not done."""
        if self._report is None and self._chosen is not None:
            self._report = await self._async_report(self._chosen)

    async def _async_report(self, candidate: ProductCandidate) -> dict[str, Any] | None:
        """Return what this product would build for the node, or None on failure."""
        try:
            registry = await async_registry_for_candidate(self.hass, candidate)
            preview = build_preview(
                registry, self._node_id, self._node_config, self._node_params
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            # Worth a traceback, but not worth failing the setup over: a
            # rehearsal that raises is refused rather than bound blindly.
            _LOGGER.exception(
                "Could not summarise %s for %s", candidate.id, self._node_id
            )
            return None

        return setup_report(preview)

    def _misfit(self) -> str | None:
        """Return why the node read is not the chosen product's, or None.

        The check that counts: the mDNS record was only a headline, and a
        cloud device gave none. The SDK is judged first; the model only when
        the device advertised one.
        """
        assert self._chosen is not None
        if (reason := sdk_misfit(self._chosen, self._sdk)) is not None:
            return reason
        if not self._identity_advertised:
            return None
        return misfit(self._chosen, reported_model(self._node_config))

    async def _async_show_device_mismatch(self, reason: str) -> ConfigFlowResult:
        """Say that the device is not the chosen product's, and offer another.

        The product and the model can be ``*``, so both are escaped for the
        Markdown the form is rendered as.
        """
        chosen = self._chosen
        return self.async_show_form(
            step_id=STEP_DEVICE_MISMATCH,
            data_schema=vol.Schema({}),
            description_placeholders={
                PLACEHOLDER_PRODUCT: markdown_literal(
                    self._product_title(chosen) if chosen else NOTHING
                ),
                PLACEHOLDER_REASON: await self._async_message(
                    f"{MESSAGE_MISMATCH_PREFIX}{reason}"
                ),
                PLACEHOLDER_REPORTED_MODEL: markdown_literal(
                    reported_model(self._node_config) or NOTHING
                ),
            },
        )

    def _log_setup_report(self) -> None:
        """Write what the product builds, for someone reading the log.

        The form that used to spell this out is gone: end users do not act on
        entity counts. A skipped entity and an undeclared type are already
        logged by the resolver; this line is the one-place count.
        """
        report = self._report or {}
        created = report.get("created") or []
        skipped = report.get("skipped") or []
        unknown = report.get("unknown_types") or []
        product = self._chosen.id if self._chosen else "?"
        names = [str(entry.get("name") or entry.get("key")) for entry in created]
        _LOGGER.debug(
            "Product %s on %s creates %d entities: %s",
            product,
            self._node_id,
            len(created),
            ", ".join(names) if names else "none",
        )
        if skipped:
            left_out = [str(entry.get("name") or entry.get("key")) for entry in skipped]
            _LOGGER.info(
                "Product %s on %s left out %d entities: %s",
                product,
                self._node_id,
                len(skipped),
                ", ".join(left_out),
            )
        if unknown:
            types = [str(entry.get("type")) for entry in unknown]
            _LOGGER.info(
                "Product %s on %s has %d types with no profile: %s",
                product,
                self._node_id,
                len(unknown),
                ", ".join(types),
            )

    async def _async_summary(self) -> ConfigFlowResult:
        """Rehearse the chosen product against the node, then bind it.

        A node that never said what it is made of, or a rehearsal that failed,
        ends the flow rather than binding a choice nobody has seen the result of.
        What the product would build is written to the log, not shown as a form.
        """
        assert self._chosen is not None
        if not self._node_config:
            return self.async_abort(reason=ABORT_NODE_UNREAD)
        if (reason := self._misfit()) is not None:
            return await self._async_show_device_mismatch(reason)

        await self._async_rehearse()
        if self._report is None:
            return self.async_abort(reason=ABORT_SUMMARY_FAILED)
        self._log_setup_report()
        return await self._async_confirm()

    async def async_step_device_mismatch(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """The device is not the chosen product's; the way on is another product."""
        if user_input is not None:
            return await self._async_back_to_vendors()
        return await self._async_summary()

    @abstractmethod
    async def _async_confirm(self) -> ConfigFlowResult:
        """Act on a confirmed choice: create the entry, or rebind the existing one.

        The one thing the two flows do not share.
        """

    @abstractmethod
    async def _async_back_to_vendors(self) -> ConfigFlowResult:
        """Show the vendor step again, through the flow's own step method."""
