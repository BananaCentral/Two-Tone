# Redirect

While active, Redirect transfers the source-defined percentage of damage received by other allies to the user for the source-defined duration.

The current implementation splits incoming damage after mitigation and before shields. Each recipient's own shield absorbs their portion. Redirected damage cannot be redirected again and does not roll critical hits or apply defenses a second time. Direct and periodic damage can be redirected. Self-inflicted HP costs are excluded.

Duration ticks at the end of the protector's turns, excluding the activation turn. Stunned turns count. Reapplication refreshes the duration and replaces the percentage. If multiple protectors cover an ally, the first living protector in formation order takes the transfer. Damage exceeding the protector's remaining shield and HP is discarded.

No existing character or rune has been assigned Redirect yet.
