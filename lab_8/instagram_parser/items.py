import scrapy


class ProfileItem(scrapy.Item):
    user_id = scrapy.Field()
    username = scrapy.Field()
    full_name = scrapy.Field()
    profile_pic_url = scrapy.Field()


class RelationItem(scrapy.Item):
    owner_id = scrapy.Field()
    owner_username = scrapy.Field()

    related_user_id = scrapy.Field()
    related_username = scrapy.Field()

    relation = scrapy.Field()