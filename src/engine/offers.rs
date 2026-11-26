use crate::routing::{RouteTable, UnroutedOffer};

use super::Offer;

/// Borrow the explicit fixture input or run the same transitions against
/// packet metadata and a separately owned table of verified immutable routes.
pub(super) enum Offers<'a> {
    Explicit(&'a [Offer]),
    Planned(&'a [UnroutedOffer], &'a RouteTable),
}

pub(super) struct OfferView<'a> {
    pub(super) cycle: u64,
    pub(super) source: u64,
    pub(super) destination: u64,
    pub(super) bytes: u64,
    pub(super) route: RouteView<'a>,
}

pub(super) enum RouteView<'a> {
    Explicit(&'a [u64]),
    Compact(&'a [u8]),
}

impl RouteView<'_> {
    pub(super) fn is_empty(&self) -> bool {
        match self {
            Self::Explicit(path) => path.is_empty(),
            Self::Compact(path) => path.is_empty(),
        }
    }

    pub(super) fn get(&self, index: usize) -> Option<u64> {
        match self {
            Self::Explicit(path) => path.get(index).copied(),
            Self::Compact(path) => path.get(index).copied().map(u64::from),
        }
    }
}

impl<'a> Offers<'a> {
    pub(super) fn len(&self) -> usize {
        match self {
            Self::Explicit(offers) => offers.len(),
            Self::Planned(offers, _) => offers.len(),
        }
    }

    pub(super) fn request(&self, id: usize) -> OfferView<'a> {
        match self {
            Self::Explicit(offers) => {
                let offer = &offers[id];
                OfferView {
                    cycle: offer.cycle,
                    source: offer.source,
                    destination: offer.destination,
                    bytes: offer.bytes,
                    route: RouteView::Explicit(&offer.route),
                }
            }
            Self::Planned(offers, _) => self.planned(&offers[id]),
        }
    }

    pub(super) fn planned(&self, offer: &UnroutedOffer) -> OfferView<'a> {
        let Self::Planned(_, routes) = self else {
            unreachable!("memory responses require planned routes");
        };
        OfferView {
            cycle: offer.cycle,
            source: offer.source,
            destination: offer.destination,
            bytes: offer.bytes,
            route: RouteView::Compact(routes.path(offer.source, offer.destination)),
        }
    }
}
